# The brief

Your company runs a messaging platform. About 30,000 businesses, from
clinics and gyms to shops and delivery firms, use it to send their own
customers text messages and emails: appointment reminders, delivery
updates, offers. Most messages carry a link, and in a text message a long
tracking URL eats the space and looks like spam. So the platform shortens
links: `lnk.example/k7Rt2Qa` sends whoever opens it on to the long URL, and
the business sees how many people clicked.

You are asked to design that short-link service.

## Who uses it

- **Business customers** create links through the platform's API, mostly in
  bulk when they schedule a campaign, sometimes one at a time in the web
  dashboard. A campaign can give every recipient a personal link, to a
  delivery-tracking page for example, so one send can create a million
  links. Customers read click reports in the dashboard.
- **Recipients** open the links on their phones, anywhere in the world,
  without signing in to anything.
- **Free users.** Anyone can now sign up on the website and shorten links
  free of charge, and spammers have noticed.
- **The trust and safety team** takes down links that lead to phishing or
  malware.

## The scale

Treat these as given: they are this brief's assumptions.

- 8 million new links on an average day. Campaign tools create them in
  bursts of up to 3,000 a second.
- 400 million redirects on an average day. The busiest hours run at about
  3 times the average rate, and a big campaign or a link spreading on social
  media can triple that for a few minutes. The most popular single link can
  draw 20,000 clicks a second.
- Links without an expiry date stay valid for as long as the service runs:
  plan for 10 years.

## The hard constraints

- **A link can't be recalled.** Once a message is sent, its link must keep
  working, and keep pointing at the same URL, until it expires or is taken
  down. No two links may ever share a code.
- **Redirects come first.** They must succeed 99.99% of the time in every
  month and add under 20 ms at the 99th percentile inside your servers.
  Creating links and showing reports may degrade before redirects do.
- **Codes must not be guessable** from one another: some personal links open
  pages that show a name and an address.
- **Takedown within 5 minutes.** Once a link is confirmed as phishing,
  nobody who opens it more than 5 minutes later may reach the target.
- **Reports within 5 minutes.** Customers see clicks per link by hour,
  country, device type and referring site, at most 5 minutes behind, with
  link previews and security scanners counted apart from people wherever
  the two can be told apart.

## Before you read on

Write your own design first: your requirements and scope cuts, the few
estimates that decide something, the API and the data model, a diagram,
and then the hard parts, above all how you make the codes and how you serve
the redirects. Give it about 45 minutes, as in an interview (topic 1,
Estimates and scaling basics, suggests how to spend them). "Write a design"
below starts a file with this brief and a heading for each point a good
answer covers.

The next pages give one worked answer. It is not the only good one: each
deep dive names the main alternatives and when each would win.
