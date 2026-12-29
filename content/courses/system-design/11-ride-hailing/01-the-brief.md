# The brief

Your company runs a ride-hailing app in 300 cities across Europe and North
America. A rider sets a destination, sees a price and asks for a car; a
nearby driver gets an offer, accepts it, picks the rider up and drives them
there. Drivers are independent: they go online when they choose and turn
down offers they don't want.

You are asked to design the backend that matches riders with drivers and
runs each trip.

## Who uses it

- **Riders** see cars near them on a map, get a price before they book,
  then watch their driver approach.
- **Drivers** keep the app open while online; it reports where they are
  and shows each offer with a countdown.
- **City operations teams** draw zones such as airports and set each
  city's pricing rules.
- **The support and safety team** reviews trips after complaints, using
  each trip's route.

## The scale

Treat these as given.

- 12 million trips on an average day. The busiest hour runs at 2.5 times
  the average rate, and a concert ending or a sudden storm can triple
  requests in one district for 20 minutes.
- Up to 800,000 drivers online at the busiest moment, up to 60,000 of them
  in the largest city. While online, the driver app sends its position
  every 4 seconds.
- A trip lasts 20 minutes on average, and a driver takes about 6 minutes to
  reach the pickup.
- Up to 150,000 riders at a time look at the map of nearby cars before
  booking, refreshed every 5 seconds.
- Each city is served from one of four cloud regions, two on each
  continent.

## The hard constraints

- **One driver, one ride.** A driver is never offered two rides at once or
  assigned two, and a ride never gets two drivers, whatever retries,
  crashes or failovers happen.
- **Quick answers.** A first offer reaches a driver within 2 seconds of the
  request at the 99th percentile, inside your servers. A driver has 10
  seconds to answer. Within 3 minutes every rider has a driver or is told
  that none is free.
- **Fresh positions.** Matching never uses a position over 10 seconds old,
  and a rider watching their driver sees positions at most 5 seconds old
  at the 99th percentile, inside your servers.
- **Trips survive failures.** Once a driver accepts, the trip, each change
  to its state and its route must survive the loss of a zone or a whole
  region. Rides keep working when a zone fails. Losing a region may pause
  new requests in its cities for up to 10 minutes, but trips under way
  carry on.
- **The price shown is the price paid.** A rider pays the fare they
  accepted, surge included, whatever demand or traffic does afterwards.
- **Positions are personal data.** Only a driver's own rider sees that
  driver's exact position, and only during their trip; other riders see
  approximate positions and no identities. Positions recorded while a
  driver has no trip are deleted within 24 hours.

## Before you read on

Write your own design first: requirements and scope cuts, the estimates
that decide something, the API and the data model, a diagram, then the
hard parts, above all how you keep and search drivers' positions and how
each driver is matched once. Give it about 45 minutes, as in an interview
(topic 1, Estimates and scaling basics, suggests how to spend them).
"Write a design" below starts a file with this brief and a heading for
each point a good answer covers.

The next pages give one worked answer. It is not the only good one: each
deep dive names the main alternatives and when each would win.
