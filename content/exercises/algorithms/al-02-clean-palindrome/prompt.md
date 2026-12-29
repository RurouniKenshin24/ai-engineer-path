# Palindrome after cleaning

The staff newsletter runs a palindrome contest on its puzzle page: readers send in phrases that
read the same backwards as forwards. Entries arrive with spaces, punctuation and capital letters
in odd places, so the entry form checks each phrase the way a reader would, by its letters and
digits alone.

## Task

Write `is_clean_palindrome(text)`. It returns `True` if `text` reads the same backwards as
forwards once everything except letters and digits is removed, and `False` otherwise.

- Only the letters `a` to `z` and `A` to `Z` and the digits `0` to `9` count. Spaces,
  punctuation and every other character are skipped.
- Case does not matter: `T` and `t` are the same letter.
- Text with no letters or digits at all, including the empty string, counts as a palindrome.

## Examples

```python
is_clean_palindrome("Top spot!")
# True     "topspot" reads the same backwards

is_clean_palindrome("Top spots")
# False    "topspots" backwards is "stopspot"

is_clean_palindrome("Ref 7-2-7, FER")
# True     "ref727fer"

is_clean_palindrome("?!")
# True     there is nothing to compare
```

## Constraints

- `text` is ASCII and has at most 600,000 characters.
