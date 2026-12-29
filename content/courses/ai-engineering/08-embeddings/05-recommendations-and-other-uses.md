# Recommendations and other uses

Search starts from a query someone typed. Many other features start from an
item or a person, and the same vectors serve them.

## More like this

To show articles like the one a reader has open, embed each item's text,
such as its title, description and tags, and return the item's nearest
neighbours, leaving out the item itself. Two problems show up quickly:
near-copies of the item crowd the top of the list, and "similar" can mean
"the same thing again" when the reader wanted something next.

## From a person's history

To recommend from what someone liked, build a taste vector: the average of
the unit vectors of the items they liked, scaled back to length 1. Rank the
items they have not seen against it.

```python
import math


def unit(v):
    length = math.hypot(*v)
    if length == 0:
        raise ValueError("a zero vector has no direction")
    return [x / length for x in v]


def taste(liked):
    """The direction of the user's liked items, as one unit vector."""
    if not liked:
        raise ValueError("no history yet: use another way to pick")
    columns = zip(*liked, strict=True)
    mean = [sum(column) / len(liked) for column in columns]
    return unit(mean)
```

The average has limits:

- **It blurs mixed interests.** Someone who reads about both cooking and
  tax law gets a vector halfway between, close to neither. Keep one vector
  per interest by clustering their history, or score each candidate
  against each liked item and keep its best score.
- **Old tastes linger.** Weight recent items more, or use only the last
  few dozen.
- **New users have no history.** Start from popular items or ask for a few
  interests; the code above refuses an empty list rather than guess.

## Embeddings and behaviour

Recommender systems have long learned from behaviour instead of content:
collaborative filtering recommends what people with similar histories
liked, and Google's recommendation course shows how it learns an
embedding for every user and item from their interactions. In such
embeddings, items that many people use tend to get longer vectors, so the
dot product favours popular items while the cosine ignores popularity: a
choice to make on purpose. Behaviour reveals patterns no text does, but a
brand-new item that nobody has used yet gives it nothing to learn from,
which is called the cold-start problem. A text embedding exists from the
moment an item is written, so content embeddings cover new items while
behaviour builds up. Large systems often work in stages: a fast step
narrows a huge catalogue to hundreds or thousands of candidates, and a
more precise model, often trained on behaviour, scores and orders them.

Pure similarity also returns sameness. **Maximal marginal relevance**
(Carbonell and Goldstein, 1998) builds the list one item at a time and
picks, at each step, the candidate with the best balance of similarity to
the target and dissimilarity to the items already chosen, with a weight
that sets the balance. Use it for search results too, when the top
passages repeat each other.

## Other uses

The same vectors and the same cosine power several other features:

- **Clustering:** group vectors, with k-means for example, to find themes,
  such as the main complaints in a thousand product reviews, then ask a
  chat model to name each cluster from a few of its members.
- **Classification:** embed a few labelled examples of each class and give
  new text the label of the nearest class, or train a small classifier on
  the vectors. At high volumes this is usually much cheaper and faster
  than a chat model call per item.
- **Duplicates:** pairs whose similarity is above a cut-off, tuned on
  labelled pairs, are candidates for merging, such as reworded copies in a
  fine-tuning set (topic 7, Fine-tuning).
- **Anomalies:** an item far from everything else deserves a look.

Each of these depends on the same choices as search: one model for every
vector, a similarity measure chosen on purpose, and cut-offs tuned on
labelled examples rather than guessed.

Sources: [Google recommendation systems course](https://developers.google.com/machine-learning/recommendation),
[Google on candidate generation](https://developers.google.com/machine-learning/recommendation/overview/candidate-generation),
[Google on collaborative filtering and cold start](https://developers.google.com/machine-learning/recommendation/collaborative/summary),
[OpenAI embeddings use cases](https://developers.openai.com/api/docs/guides/embeddings).
