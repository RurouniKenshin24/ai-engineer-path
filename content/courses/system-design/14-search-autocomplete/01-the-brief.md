# The brief

Your company runs an online marketplace in six European countries,
selling everything from phone cases to garden furniture, its own stock and
that of about 40,000 independent sellers. Every page of the website, and
the app's home screen, starts with a search box. As a shopper types,
suggested searches drop down below it: type `lauf` on the German site and
it offers `laufschuhe herren`, men's running shoes, before the word is
finished.

You are asked to design that autocomplete service.

## Who uses it

- **Shoppers,** two thirds of them in the app and most on phones, expect
  the list to keep up with their typing, and many pick a suggestion after
  three or four letters. Signed-in shoppers expect their own recent
  searches near the top.
- **Sellers** want their products among the suggestions, and a few run
  scripts that search for them again and again to put them there.
- **The trust and safety team** removes suggestions that are offensive or
  dangerous, defame a person or a brand, or reveal someone's personal
  details, often minutes after a complaint.
- **The search team** tunes the scoring, and tries each change on a few
  shoppers first.

## The scale

These are the brief's assumptions.

- 120 million searches a day across the six countries, a third of them in
  the largest. Each country has its own suggestions in its own language.
- About 7 requests for suggestions per search: one when the box is tapped,
  then about one per character typed before the shopper picks a
  suggestion or presses search.
- The busiest hour of an ordinary day runs at about 3 times the day's
  average rate. On the two days of the yearly sale, traffic doubles that.
- A list holds up to 8 suggestions, drawn from what shoppers searched in
  the last 28 days.
- The company runs its services in two cloud regions in Europe and
  delivers pages and images through a CDN with locations in all six
  countries.

## The hard constraints

- **As fast as typing.** The list must be on screen within 100 ms of a
  keystroke for at least 90% of keystrokes, timed in the app and site.
- **Never in the way.** If suggestions fail, searching must still work.
  Suggestions must answer 99.9% of requests in every month.
- **Fresh when it matters.** Lists may be a day old, but a query that at
  least 300 different shoppers in one country search within 15 minutes,
  such as a phone on its launch day, must be suggested within 30 minutes
  of passing that mark, unless it is filtered out.
- **Nothing personal.** Never suggest a query that fewer than 20 different
  shoppers searched in the last 28 days: it might hold a name, an address
  or a phone number. Never show one shopper's searches to another.
- **Removed within 10 minutes.** Offensive and unsafe suggestions are
  filtered out, and once trust and safety removes one, nobody may see it
  more than 10 minutes later.

## Before you read on

Write your own design first: requirements and scope cuts, the estimates
that decide something, the API and the data model, a diagram, and the
hard parts, above all how a lookup finds the best 8 completions and how a
list reaches a phone within 100 ms. Give it about 45 minutes, as in an
interview (topic 1, Estimates and scaling basics, suggests how to spend
them). "Write a design" below starts a file with this brief and a heading
for each point a good answer covers.

The next pages give one worked answer. It is not the only good one: each
deep dive names the main alternatives and when each would win.
