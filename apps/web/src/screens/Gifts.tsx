import { List } from "../components/List";
import { useEffect, useState } from "react";
import { Cake, Gift, Trash2, X } from "lucide-react";
import { gifts, type GiftPerson } from "../api/everyday";
import { refreshResource, useResource } from "../api/resource";
import { Glass } from "../components/Glass";
import { NotLoaded } from "../components/NotLoaded";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function birthdayText(p: GiftPerson): string {
  if (!p.birthday) return "Birthday not set";
  const [m, d] = p.birthday.split("-").map(Number);
  const when = `${d} ${MONTHS[m - 1]}`;
  if (p.days === 0) return `Birthday today (${when})`;
  return `Birthday ${when}, in ${p.days} day${p.days === 1 ? "" : "s"}`;
}

function Person({ p }: { p: GiftPerson }) {
  const [idea, setIdea] = useState("");
  const [bday, setBday] = useState(p.birthday ? `2000-${p.birthday}` : "");
  const [editing, setEditing] = useState(false);
  const act = async (fn: () => Promise<unknown>) => { await fn().catch(() => undefined); refreshResource("gifts"); };
  const open = p.ideas.filter((i) => !i.given);
  const given = p.ideas.filter((i) => i.given);
  return (
    <Glass as="section" data-feature-skip className="widget" style={{ minHeight: 0 }} aria-label={`Gift ideas for ${p.name}`}>
      <header className="widget__head"><Gift aria-hidden="true" /><span>{p.name}</span>
        <button type="button" className="icon-link" style={{ marginLeft: "auto" }} aria-label={`Remove ${p.name}`}
          onClick={() => { if (window.confirm(`Remove ${p.name} and their ideas?`)) void act(() => gifts.remove(p.name)); }}><Trash2 size={15} aria-hidden="true" /></button>
      </header>
      <p className={p.days != null && p.days <= 14 ? "tone-warning" : "muted"} style={{ margin: 0, fontSize: 14 }}>
        <Cake size={13} aria-hidden="true" /> {birthdayText(p)}{" "}
        <button type="button" className="chip chip--button" onClick={() => setEditing(!editing)}>{p.birthday ? "Change" : "Set it"}</button>
      </p>
      {editing && (
        <div className="row" style={{ gap: 6 }}>
          <input className="field" type="date" aria-label={`${p.name}'s birthday`} value={bday} onChange={(e) => setBday(e.target.value)} style={{ width: "auto" }} />
          <button type="button" className="button button--small button--primary" disabled={!bday}
            onClick={() => { setEditing(false); void act(() => gifts.birthday(p.name, bday.slice(5))); }}>Save</button>
        </div>
      )}
      {open.length > 0 ? (
        <List className="everyday-list">
          {open.map((i) => (
            <li key={i.id} className="everyday-row">
              <span className="everyday-row__main">{i.text}<span className="item__subtitle" style={{ display: "block" }}>from {i.source}</span></span>
              <span className="everyday-row__actions">
                <button type="button" className="chip chip--button" onClick={() => act(() => gifts.given(p.name, i.id))}>Given</button>
                <button type="button" className="icon-link" aria-label={`Remove ${i.text}`} onClick={() => act(() => gifts.remove(p.name, i.id))}><X size={15} aria-hidden="true" /></button>
              </span>
            </li>
          ))}
        </List>
      ) : <p className="muted" style={{ margin: 0, fontSize: 14 }}>No ideas yet.</p>}
      {given.length > 0 && <p className="muted" style={{ margin: 0, fontSize: 13 }}>Given: {given.map((i) => i.text).join("; ")}</p>}
      <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); if (idea.trim()) { void act(() => gifts.idea(p.name, idea.trim())); setIdea(""); } }}>
        <input className="field" value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="Add an idea" aria-label={`An idea for ${p.name}`} />
        <button type="submit" className="button button--small" disabled={!idea.trim()}>Add</button>
      </form>
    </Glass>
  );
}

/** 12.18: gift ideas kept on each person, and a reminder two weeks before their birthday. */
export function GiftsScreen() {
  useEffect(() => { document.title = "Gift ideas · SirisOS"; }, []);
  const list = useResource("gifts", () => gifts.list(), { staleMs: 30_000 });
  const [person, setPerson] = useState("");
  const [idea, setIdea] = useState("");
  const people = list.data?.people ?? [];
  return (
    <>
      <header className="page-head"><div><p className="page-head__eyebrow">Life Admin</p><h1 className="page-head__title">Gift ideas</h1></div></header>
      <div className="stack" style={{ marginTop: 16 }}>
        <Glass as="section" className="widget" style={{ minHeight: 0 }} aria-label="Add a gift idea">
          <form className="row" style={{ gap: 6, flexWrap: "wrap" }} onSubmit={(e) => {
            e.preventDefault();
            if (person.trim() && idea.trim()) { void gifts.idea(person.trim(), idea.trim()).then(() => refreshResource("gifts")); setIdea(""); }
          }}>
            <input className="field" style={{ flex: "1 1 120px" }} value={person} onChange={(e) => setPerson(e.target.value)} placeholder="Who" aria-label="Who it's for" list="gift-people" />
            <datalist id="gift-people">{people.map((p) => <option key={p.name} value={p.name} />)}</datalist>
            <input className="field" style={{ flex: "3 1 200px" }} value={idea} onChange={(e) => setIdea(e.target.value)} placeholder="The idea" aria-label="The idea" />
            <button type="submit" className="button button--primary button--small" disabled={!person.trim() || !idea.trim()}>Keep it</button>
          </form>
          <p className="muted" style={{ margin: 0, fontSize: 12 }}>Also from quick capture or chat ("gift idea for Mum: a pasta maker"), and Siris notes that say "gift idea". Birthdays come from the calendar too. Two weeks before one, a notification with the ideas.</p>
        </Glass>
        <NotLoaded res={list} what="your gift ideas" />
        {list.data && !people.length && <p className="muted" style={{ margin: "0 6px" }}>No one yet.</p>}
        {people.map((p) => <Person key={p.name} p={p} />)}
      </div>
    </>
  );
}
