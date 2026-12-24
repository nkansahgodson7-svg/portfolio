# Godson Nkansah: portfolio

A scroll-driven 3D portfolio. A stylised character reacts to the cursor while the camera moves through my résumé and projects. Its face wears stickers for the languages, tools and projects I work on; at the toolkit stop, click one to read about it.

Built with React, TypeScript, React Three Fiber and Vite.

## Run it

```bash
cd web
npm install
npm run dev      # http://localhost:5173
npm run build    # type-check and bundle to web/dist
```

## Change it

| What | Where |
|---|---|
| Intro | `COPY` in `web/src/App.tsx` |
| Résumé | `web/src/ui/Resume.tsx` |
| Projects | `web/src/data/works.ts` and `web/src/content/works/*.md` |
| Stickers | `web/src/data/stickers.ts` |
| Character and camera path | `blender/build_me.py`, run with `uv run blender/build_me.py` |

## Credits

Based on [sen-3d-resume](https://github.com/dayinji/sen-3d-resume) by Sen Zheng, whose code is under the MIT License (see `LICENSE`). The character, text and screenshots here are my own; see `NOTICE`.
