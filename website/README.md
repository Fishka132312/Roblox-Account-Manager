# Website

## Add media (no code needed)
| What | Folder | File names |
|---|---|---|
| Alt card videos | `public/alts/` | `1.mp4` … `6.mp4` (number = card number) |
| Screenshots | `public/screens/` | `1.png` … `6.png` |

Missing files are fine. Use H.264 MP4, 16:9, ideally under 10 MB. Hide cookies, names and webhooks before recording.

## Where to change things (`src/App.tsx`)
- `FEATURES`: the big feature rows
- `MARQUEE`: the words in the moving bands
- `SCATTER`: the number of Alt cards and where they start
- `src/index.css`: colors, blur (`.blob`), cursor glow (`.glow`)

## Run locally
    npm install
    npm run dev

Push to `main` and GitHub Actions publishes the site.
