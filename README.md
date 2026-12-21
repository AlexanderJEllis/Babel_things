# babel_scripts

## word_finder.py

Finds Scrabble-dictionary words that can be built from a set of letters (up to 50).
Each letter is used at most once per word, like tiles on a rack. Use `?` or `_` for a blank.

A number before a letter repeats it: `5i3o6p` means 5 i's, 3 o's and 6 p's, and `2?` means two blanks.
Plain and counted letters can be mixed: `retain2s` is r, e, t, a, i, n, s, s. The same works for `--require` (`-r 2e`).

Needs Python 3, with no extra packages.

```bash
python3 word_finder.py retains                          # all words from these letters
python3 word_finder.py 5i3o6p                           # 5 i's, 3 o's, 6 p's
python3 word_finder.py retainsdog -l 5,7                # only 5- and 7-letter words
python3 word_finder.py 2r2e2t2s2a2i2n -e               # words that start and end with the same letter
python3 word_finder.py 2r2e2c2a2l2v -P                  # palindromes
python3 word_finder.py 3e3s3t2a2r --count 3             # some letter appears 3+ times
python3 word_finder.py abcdeiglnorst --prefix re        # words starting with "re"
python3 word_finder.py abcdeiglnorst --suffix ing       # words ending with "ing"
python3 word_finder.py abcdeiglnorst -p re -s ing       # both
python3 word_finder.py "aeinst?" --min 7 --sort score   # 7+ letters with one blank tile
python3 word_finder.py abcdeiglnorst -r bg              # every word must contain both b and g
python3 word_finder.py retains -t verb                  # only words that can be verbs
python3 word_finder.py retainsdog --vowels 3 -t noun   # nouns with exactly 3 vowels
python3 word_finder.py retainsdog --use-all             # word combinations using every letter
python3 word_finder.py -i retainsdog                    # interactive mode (see below)
```

The prefix and suffix are made from your letters: they use up tiles, and they may not overlap.

To allow several prefixes or suffixes, separate them with commas (or repeat the flag). Within one flag the options are OR; between `-p` and `-s` it is AND:

```bash
python3 word_finder.py abcdeiglnorst -p re,de                # starts with re OR de
python3 word_finder.py abcdeiglnorst -p re -p de             # same thing
python3 word_finder.py abcdeiglnorst -p re,de -s ing,s       # (re OR de) AND (ing OR s)
```

If an option can't be made from your letters, a note says so and it is skipped. The search stops with an error only if none of the options can be made.

Results are listed from shortest to longest, under a heading for each word length. Within each length, words that start with the same letter share one line, separated by ", ".

### Options

| Option | Meaning |
|---|---|
| `-p`, `--prefix` | the word must start with this. Separate alternatives with commas for OR: `-p re,un` |
| `-s`, `--suffix` | the word must end with this. Separate alternatives with commas for OR: `-s ing,ed` |
| `-r`, `--require` | letters every word must contain, taken from your letters. Repeat a letter, or put a number before it, to require it more than once (`-r ee` or `-r 2e`) |
| `-t`, `--pos` | only words that can be this part of speech: `noun`, `verb`, `adj` (or `adv`). Use `-t noun,verb` to allow either |
| `-e`, `--same-ends` | only words that start and end with the same letter, like "stress" or "gang" |
| `--count` | `--count 3`: some letter (any letter) appears at least 3 times. `--count -2`: no letter appears more than 2 times (`--count -1` means no repeated letters at all). To name the letter, use `-r 3e` instead |
| `-P`, `--palindrome` | only words that read the same backwards, like "level" or "radar" (capital P) |
| `--vowels` | how many vowels (a, e, i, o, u) each word has: `3` (exactly), `2-4` (between), `3+` (at least) or `-2` (at most) |
| `--consonants` | how many consonants each word has, written the same way. Y counts as a consonant |
| `-d`, `--dict` | `all` (default: the three lists combined), `twl` (North American TWL06), `sowpods` (international/Collins), `enable`, or a path to a word-list file |
| `-l`, `--length` | only words of these lengths: `7`, `5,7` (5 or 7) or `5-7` (5 to 7), and mixes like `3,5-7`. Overrides `--min` / `--max` |
| `--min` / `--max` | minimum and maximum word length. The default minimum is 3, so two-letter words are left out. Words are never longer than 15 letters (the width of a Scrabble board), so `--max` can be at most 15 |
| `--sort` | order of words within each line: `alpha` (default) or `score` (tile points; blanks score 0) |
| `-n`, `--limit` | show at most N words |
| `--plain` | print one result per line, for piping into other commands |
| `-a`, `--use-all` | find combinations of words that together use every letter exactly once (see below) |
| `--max-words` | with `--use-all`: the most words allowed in one combination |
| `--time-limit` | with `--use-all`: stop searching after this many seconds (default 60; `0` means no limit) |

### Filtering by part of speech (`--pos`)

Parts of speech come from [WordNet](https://wordnet.princeton.edu/), which is downloaded into `dictionaries/wordnet/` the first time you use `--pos`.
WordNet lists base forms only ("retain", "stain"), so the script also recognises inflected forms such as "retains", "stained", "nastier" and "women".
A word counts if it can be that part of speech in any sense, so "stain" is both a noun and a verb.
Many obscure Scrabble-only words (like "anestri" or "starnie") are not in WordNet, so `--pos` leaves them out.

### Using every letter (`--use-all`)

`-a` / `--use-all` looks for sets of words that, together, use each provided letter exactly once.
Each word has at least `--min` letters (3 by default). The output is grouped by how many words a combination has, fewest first.
Words separated by `/` are anagrams of each other, and any one of them works:

```
=== 2 words ===
  anestri/antsier/nastier/ratines/resiant/retains/retinas/retsina/stainer/starnie/stearin + dog/god
```

- It shows 100 combinations by default; use `-n` to change that. Once it reaches the limit it stops searching, so for large racks those may not be the combinations with the fewest words. Use `--max-words` to ask for short combinations.
- With `--prefix`, `--suffix`, `--require`, `--vowels`, `--consonants`, `--same-ends` or `--palindrome`, at least one word in each combination must meet all of them.
- `--count` applies to every word in a combination. With `--count 2`, every word has some letter at least twice. With `--count -1`, no word repeats a letter.
- With `--pos` (`-t`), each combination must contain at least one word of that part of speech. Results are then grouped by how many such words they contain, most first, instead of by word count. Matching words are marked with `*` and listed first among their anagrams:

  ```
  === 2 adjectives ===
    adoring*/gradino/roading + set*/est/tes

  === 1 adjective ===
    nastier*/anestri/antsier/ratines/... + dog/god
  ```
- Blank tiles are not supported in this mode.
- For awkward racks (lots of Q, Z, X, J) there may be no answer, and proving that can take a long time, so the search stops at `--time-limit`.

### Interactive mode (`-i`)

`python3 word_finder.py -i` starts a session that keeps your rack between commands.
If you leave out the letters, it asks for them.
Search with any of the usual flags, play a word to take its tiles off your rack, then see what you can make with what's left.
The dictionaries load once, so each search after the first is quick.

```
$ python3 word_finder.py -i retainsdog
Rack (10 tiles): A D E G I N O R S T
> -l 7                  search with flags, exactly as on the command line
> play retains          removes R E T A I N S, then reruns the last search
Played RETAINS.
Rack (3 tiles): D G O
> -t noun               a new search on what's left
  dog, god
> undo                  puts RETAINS back
```

**Session flags.** Flags given when you start the session apply to every search in it:

```bash
python3 word_finder.py -i bcdddehimnnorrw --count -1 -l 7   # every search: no repeated letters, 7 letters
```

Flags typed at the prompt are added on top of them. A flag that takes a value replaces the session's value, so `-l 6` overrides the session's `-l 7`.
On/off flags such as `-e` can't be switched off for one search, and `-p` / `-s` options add to the session's.
Use `flags` to see, replace or clear the session flags.

| Command | What it does |
|---|---|
| `-FLAGS ...` | search your rack, e.g. `-l 5 -t noun`. `find` with no flags searches with none |
| Enter (empty line) | repeat the last search |
| `play WORD` | play a word: its tiles leave your rack (blanks fill in for missing letters), then the last search runs again. The word must be in the dictionary |
| `force WORD` | play a word even if it isn't in the dictionary |
| `undo` | put back the tiles from the last word played (repeat to go further back) |
| `add LETTERS` / `remove LETTERS` | add tiles to, or take tiles off, your rack (`2e?` counts work) |
| `new LETTERS` | replace the whole rack with these tiles and clear the play history |
| `rack` / `history` | show your rack / the words played so far |
| `flags` | show the session flags. `flags -FLAGS ...` replaces them, and `flags clear` removes them |
| `help` / `quit` | list the commands / leave (Ctrl-D also leaves) |

The first time you use a dictionary, it is downloaded into `dictionaries/`.
