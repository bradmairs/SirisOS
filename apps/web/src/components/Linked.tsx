import type { ReactNode } from "react";

const URL_IN = /(https?:\/\/[^\s<>"]+)/i;

/** A web address in plain text without what follows it in the sentence: "(see https://a.com/x)." is https://a.com/x. */
function split(found: string): [string, string] {
  let url = found.replace(/[.,;:!?'"’”]+$/, "");
  // A closing bracket is the sentence's unless the address opened one itself.
  while (/[)\]]$/.test(url) && url.split(url.endsWith(")") ? "(" : "[").length < url.split(url.at(-1)!).length) url = url.slice(0, -1).replace(/[.,;:!?'"’”]+$/, "");
  return [url, found.slice(url.length)];
}

function shown(url: string): string {
  const short = url.replace(/^https?:\/\/(?:www\.)?/i, "").replace(/\/$/, "");
  return short.length > 48 ? `${short.slice(0, 47)}…` : short;
}

/** Text with its web addresses as links that open in a new tab. Only http and https: nothing else in a message can become a link. */
export function Linked({ text }: { text: string }): ReactNode {
  return text.split(URL_IN).map((part, i) => {
    if (i % 2 === 0) return part;
    const [url, rest] = split(part);
    return [<a key={i} href={url} title={url} target="_blank" rel="noreferrer noopener">{shown(url)}</a>, rest];
  });
}

/** Text to be read aloud: nobody wants an address spelled out. */
export function withoutLinks(text: string): string {
  return text.replace(new RegExp(URL_IN, "gi"), (found) => split(found)[1]).replace(/\(\s*\)/g, "").replace(/[ \t]+([.,;:!?)]|$)/gm, "$1").replace(/\n{2,}/g, "\n").trim();
}
