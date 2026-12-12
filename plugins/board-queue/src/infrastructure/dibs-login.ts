import { homedir } from 'node:os';
import { join } from 'node:path';
import { z } from 'zod';
import { RefusedByRule } from '../domain/errors.ts';
import { readOwnerOnlyFile } from './owner-only-file.ts';
import { disk } from './place-probe.ts';
import type { PlaceProbe } from './place-probe.ts';
import { parseTomlTables } from './toml-tables.ts';

/**
 * The variables that move the yw command line tool's configuration, its
 * credentials file with it, in the order the tool reads them: the first one set
 * wins.
 */
const CONFIG_DIR_VARIABLES = ['YW_CONFIG_DIR', 'DIBS_CONFIG_DIR'] as const;
/**
 * The names the tool's configuration directory has under the configuration
 * home, in the order it looks for them; the first is also the one it creates
 * when none is there.
 */
const CONFIG_DIR_NAMES = ['yw', 'dibs'] as const;
const FILE_NAME = 'credentials.toml';
const FILE_SUBJECT = 'the dibs login file';
/** What the yw command line tool accepts as a token: printable characters, at most this many. */
const MAX_TOKEN_CHARS = 512;

/**
 * One credential as the yw command line tool writes it: the token itself, or a
 * note that the operating system's credential store holds it.
 */
const EntrySchema = z.object({
  server: z.string(),
  project: z.string(),
  token: z.string().optional(),
  keychain: z.boolean().optional(),
}).strict();

const DocumentSchema = z.object({
  root: z.object({}).strict(),
  arrays: z.object({ credential: z.array(EntrySchema).default([]) }).strict(),
});

export type DibsLoginDeps = {
  /** The server whose token is wanted, as the configuration names it. */
  server: string;
  /** The project on that server. */
  project: string;
  /** Where the file's location is read from: the variables the yw tool reads it from. */
  env: Readonly<Record<string, string | undefined>>;
  /** The operating system: on Windows the file is guarded by an access list this reader cannot check. */
  platform?: NodeJS.Platform;
  /** The account's home directory when `HOME` does not name one. */
  home?: () => string;
  /** Which of the configuration directories exist; the disk this process runs on unless a test names another. */
  places?: PlaceProbe;
};

/** Where the login file is looked for: its path, and the same place in words, which a refusal may repeat. */
type LoginLocation = { path: string; named: string };

/**
 * Where the yw command line tool keeps its logins on macOS and Linux, chosen as
 * the tool chooses it: the directory `YW_CONFIG_DIR` names, else the one
 * `DIBS_CONFIG_DIR` names; else, under `$XDG_CONFIG_HOME` or `~/.config` (macOS
 * included), the directory `yw` when it exists, else `dibs` when it exists, else
 * `yw`. A directory counts as existing whatever it holds. An empty variable
 * counts as unset, as it does for the tool itself.
 *
 * The place is also named in words, by the variable or by the directory and the
 * base it was found under, so that a refusal can say where the file was looked
 * for without repeating a path.
 */
function loginLocation(deps: DibsLoginDeps): LoginLocation {
  const variable = (name: string): string | null => {
    const value = (deps.env[name] ?? '').trim();
    return value === '' ? null : value;
  };
  for (const name of CONFIG_DIR_VARIABLES) {
    const named = variable(name);
    if (named !== null) {
      return { path: join(named, FILE_NAME), named: `${FILE_SUBJECT} in the directory ${name} names` };
    }
  }
  const explicitHome = variable('XDG_CONFIG_HOME');
  const configHome = explicitHome ?? join(variable('HOME') ?? (deps.home ?? homedir)(), '.config');
  const base = explicitHome === null ? '~/.config' : 'XDG_CONFIG_HOME';
  const places = deps.places ?? disk;
  const directory = CONFIG_DIR_NAMES.find((name) => places.isDirectory(join(configHome, name))) ?? CONFIG_DIR_NAMES[0];
  return {
    path: join(configHome, directory, FILE_NAME),
    named: `${FILE_SUBJECT} in the ${directory} directory under ${base}`,
  };
}

/** The path of the yw command line tool's login file, chosen as the tool chooses it. */
export function dibsCredentialsPath(deps: DibsLoginDeps): string {
  return loginLocation(deps).path;
}

/**
 * The token `yw login` stored on this machine for the configured server and
 * project, read at the moment of each call, so a login renewed since is the one
 * the next call sends.
 *
 * The file is read only when it is this account's own and readable by nobody
 * else, the rule the yw tool keeps for it too. A login for another server or
 * project is no login for this one, and is refused naming what the file does
 * hold — servers and projects, never a token. A login kept in the operating
 * system's credential store (`yw login --keychain`) leaves only a note in the
 * file, and is refused: that store asks the person to allow each new reader, and
 * a scheduled worker has nobody to ask. On Windows the yw tool guards the file
 * with an access list rather than with its mode, which this reader cannot check,
 * so a stored login is not read there. No message repeats the token or a line of
 * the file.
 */
export function tokenFromDibsLogin(deps: DibsLoginDeps): () => string {
  const wanted = `${deps.project} on ${deps.server}`;
  return () => {
    if ((deps.platform ?? process.platform) === 'win32') {
      throw new RefusedByRule(
        'a stored dibs login is not read on Windows; name the token in an environment variable instead',
      );
    }
    const server = normalServer(deps.server);
    if (server === null) {
      throw new RefusedByRule(`${deps.server} is no server address a dibs login is stored under`);
    }
    const { path, named } = loginLocation(deps);
    const document = DocumentSchema.safeParse(parseTomlTables(readOwnerOnlyFile(path, named).text, named));
    if (!document.success) {
      throw new RefusedByRule(`${named} holds something other than dibs logins; sign in again with dibs login`);
    }
    const entries = document.data.arrays.credential;
    const entry = entries.find((one) => one.project === deps.project && normalServer(one.server) === server);
    if (entry === undefined) {
      const held = entries.map((one) => `${one.project} on ${normalServer(one.server) ?? one.server}`);
      throw new RefusedByRule(
        `${named} holds no login for ${wanted}`
        + (held.length === 0 ? '' : ` (it holds: ${held.join(', ')})`)
        + `; run dibs login for ${deps.project} on that server, or name the token in an environment variable`,
      );
    }
    if (entry.token === undefined) {
      throw new RefusedByRule(
        entry.keychain === true
          ? `the dibs login for ${wanted} is kept in the operating system's credential store (dibs login --keychain), `
            + 'which a scheduled worker cannot read; sign in again without --keychain, '
            + 'or name the token in an environment variable'
          : `the dibs login for ${wanted} holds no token; sign in again with dibs login`,
      );
    }
    const token = entry.token.trim();
    if (token === '' || token.length > MAX_TOKEN_CHARS || !/^[\x21-\x7e]+$/.test(token)) {
      throw new RefusedByRule(`the dibs login for ${wanted} holds no valid token; sign in again with dibs login`);
    }
    return token;
  };
}

/**
 * A server's address in the one spelling the yw tool files it under: scheme and
 * host in lower case, no default port, no trailing slash. Null for text that is
 * no address.
 */
export function normalServer(address: string): string | null {
  let url: URL;
  try {
    url = new URL(address.trim());
  } catch {
    return null;
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    return null;
  }
  return `${url.protocol}//${url.host}${url.pathname.replace(/\/+$/, '')}`;
}
