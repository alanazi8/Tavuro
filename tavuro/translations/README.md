# Add your language to Tavuro

One file is all it takes. You don't need to know how to program.

1. Copy [template.json](template.json) and name it with your language's code: `fr.json` for French, `de.json` for German, `pt-BR.json` for Brazilian Portuguese.
2. At the top, write the language's own name, such as `"name": "Français"`. If it's written from right to left, set `"right to left": true`. If its lists use another comma, change `"comma"`.
3. Translate. The English is on the left; write your words on the right, between the quotes:

   ```json
   "Add to favorites": "Ajouter aux favoris",
   ```

4. Put the file in this folder, restart the app, and pick your language in **Settings** › **Appearance** › **Language**. Look around: long words may not fit on some buttons.
5. Open a pull request with **only that file**.

You don't have to finish it. Whatever is still empty shows in English, and someone else can continue later.

## Keep these as they are

- **Names in braces**, such as `{name}` or `{n}`. The app puts a title or a number there. You can move them to where your language needs them.
- `\n` (a new line), two spaces in a row, and text between `` `backticks` ``.
- Names such as Tavuro, IMDb, M3U and Xtream Codes.

Don't add links, or anything the English doesn't say.

## Texts with a number

Some texts have a form for each kind of number:

```json
"{n} days": { "one": "{n} jour", "other": "{n} jours" }
```

| Languages | Forms |
|---|---|
| Most languages | `one` for 1, `other` for the rest |
| French, Brazilian Portuguese, Hindi, Persian, Bengali | `one` for 0 and 1, `other` for the rest |
| Chinese, Japanese, Korean, Vietnamese, Thai, Indonesian, Malay | only `other` |
| Hebrew | `one` for 1, `two` for 2, `other` for the rest |
| Czech, Slovak | `one` for 1, `few` for 2 to 4, `other` for the rest |
| Polish | `one` for 1, `few` for 2 to 4, 22 to 24 and so on, `other` for the rest |
| Russian, Ukrainian, Belarusian, Serbian, Croatian, Bosnian | `one` for 1, 21, 31..., `few` for 2 to 4, 22 to 24..., `other` for the rest |
| Romanian | `one` for 1, `few` for 0 and 2 to 19, `other` for the rest |
| Arabic | `one`, `two`, `few` for 3 to 10, `many` for 11 to 99, `other` for the rest |

Does your language count in another way? Say so in the pull request, and we'll add it to the app.

## Fix a translation

Change the words in the language's file, restart the app to check them, and open a pull request.
