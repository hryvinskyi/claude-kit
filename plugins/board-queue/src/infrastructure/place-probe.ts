import { statSync } from 'node:fs';
import type { Stats } from 'node:fs';

/** What a decision about which file or directory to use needs to know of the disk. */
export type PlaceProbe = {
  /** Whether a regular file is there, following a link to one. */
  isFile(file: string): boolean;
  /** Whether a directory is there, following a link to one. */
  isDirectory(directory: string): boolean;
};

/** The disk this process runs on. A place it may not look at counts as not there. */
export const disk: PlaceProbe = {
  isFile: (file) => statOf(file)?.isFile() ?? false,
  isDirectory: (directory) => statOf(directory)?.isDirectory() ?? false,
};

function statOf(place: string): Stats | undefined {
  try {
    return statSync(place, { throwIfNoEntry: false });
  } catch {
    return undefined;
  }
}
