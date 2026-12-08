// Astral Age — the hand-in program (Node 22, standard library only).
// The entry is the keyframes sheet of the pilot video this repository holds:
// video.mp4 (1080x1920, H.264 + AAC, 58.4 s) and keyframes.jpg, the sheet
// of its 8 stills made with the exact commands in RULES.txt. This program
// copies keyframes.jpg to /output/entry.png and prints that path.
import { copyFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = fileURLToPath(new URL('.', import.meta.url));
const out = process.env.MAKEFUN_OUTPUT_DIR ?? '/output';
const entry = join(out, 'entry.png');

mkdirSync(out, { recursive: true });
copyFileSync(join(here, 'keyframes.jpg'), entry);
console.log(entry);
