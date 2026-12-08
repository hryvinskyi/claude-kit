# Engineering standards on Magento 2

The engineering standards name no framework. On a Magento 2 project these are the spellings they
mean, and they bind as the standards do.

## Architecture and tech debt on Magento 2
- **Code is written clean, always.** The outer concretes an inner layer never imports include the `ObjectManager`. The bar is also stated by the `magento2:magento2-architecture-php` skill and, for the browser code Magento ships — RequireJS/Knockout, Hyvä/Alpine, theme-assets scripts — by the `magento2:magento2-architecture-frontend` skill.
- **Debt is fixed through the rubric, not from memory.** The stack skill is `magento2:magento2-architecture-php` beside `architecture:clean-architecture-php`, and `magento2:magento2-architecture-frontend` beside `architecture:clean-architecture-js`. `ddd.md` is read whenever a Magento `Api/Data` type is touched.
- **No `final` classes.** Magento generates plugins (`…\Interceptor`) and proxies as subclasses of the class they wrap, so a `final` class cannot be intercepted or proxied; Magento code is never `final`, whatever the core rubric's examples show.
- **A module names only what it depends on.** The framework's module manifest is the `module.xml` sequence, which declares the same edges as the `composer.json` require.
- **A mapping Magento already declares is read, never written out again.** Copying one data object onto another (a quote address onto a customer address, a quote onto an order, an order address onto a quote address) follows the fieldset that core declares in `etc/fieldset.xml`. For example, `sales_convert_quote_address` / `to_customer_address` is read with `Magento\Framework\DataObject\Copy::getDataFromFieldset()` and applied with `Magento\Framework\Api\DataObjectHelper::populateWithArray()`. Do not write a list of `setX($source->getX())` lines. A hand-written list drops the fields other modules add to the fieldset through their own `fieldset.xml`, and it stays wrong when core adds a field. Code keeps only the rules the fieldset cannot express (for example, how an empty region clears the stored one), and a test proves each of them. The same holds for every list core already owns: countries, regions, address attributes, the order of address lines.

## Tests run code on Magento 2
- Parsing `di.xml`/`config.xml`/layout XML in a test is reading a project file and asserting its structure.
- The build step that compiles the container and proves the wiring is `setup:di:compile` (`bin/magento setup:di:compile`).

## A test proves a rule on Magento 2
- The cheapest level is a unit test with no application. An integration test bootstraps the application and applies its fixtures for every test method and for every data-provider row, so a table belongs in an integration test only when each row needs the application, the database or a request.
- The gate that already proves wiring is `setup:di:compile`: a test that asks the object manager for a class and asserts its type proves what the compile proves, unless the type is chosen by the configuration the test is about.
