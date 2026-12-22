// Squeeze the built app once, as far as it goes (NEXT_VERSION). nginx sends the ready-made .br or .gz file, so opening
// SirisOS downloads about a fifth less and the server never compresses these again.
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";

const root = process.argv[2] ?? "dist";
const total = { was: 0, gz: 0, br: 0 };

function walk(dir) {
  for (const name of readdirSync(dir)) {
    const file = join(dir, name);
    if (statSync(file).isDirectory()) walk(file);
    else if (/\.(js|css|svg|html|webmanifest|json)$/.test(name) && statSync(file).size > 512) {
      const raw = readFileSync(file);
      const br = brotliCompressSync(raw, { params: { [constants.BROTLI_PARAM_QUALITY]: 11, [constants.BROTLI_PARAM_SIZE_HINT]: raw.length } });
      const gz = gzipSync(raw, { level: 9 });
      if (br.length < raw.length) writeFileSync(`${file}.br`, br);
      if (gz.length < raw.length) writeFileSync(`${file}.gz`, gz);
      total.was += raw.length; total.gz += gz.length; total.br += br.length;
    }
  }
}

walk(root);
console.log(`Compressed: ${Math.round(total.was / 1024)} KB, ${Math.round(total.gz / 1024)} KB as gzip, ${Math.round(total.br / 1024)} KB as brotli`);
