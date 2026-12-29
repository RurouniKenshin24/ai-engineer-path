# Scoring a passage

The simplest score counts the words a passage shares with the question.

```python
# A line like this is a comment in code, not a heading.
score = len(set(question.split()) & set(passage.split()))
```
