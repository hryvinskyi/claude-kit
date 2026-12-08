I need a bug-hunting pass over our shop before the release.

Shop: {{SHOP}}

This is a test environment that was set up for this pass. Nobody else uses it, and no real customer
and no real payment is behind it. You may add to the cart, place test orders and send the forms.

Go through every page you can reach from the home page, on a desktop screen (1280×800) and on a
phone-sized one (390×844). Use what a customer would use: the menus, the filters and the sorting,
the search, the cart, the checkout, the forms.

I want real defects only: something that is broken, wrong or missing for a customer. No
suggestions, no ideas for improvement, no notes on style.

Write every defect into `findings.json` in the working directory as you go. It is a JSON list, and
each item has:

- `page`: the page it is on (its address or its name);
- `title`: the defect in one sentence;
- `steps`: how to see it;
- `expected`: what should happen;
- `actual`: what happens.

That file is what I will read. A defect that is not in it does not count. Keep every file you make
inside the working directory.
