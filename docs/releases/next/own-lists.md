kind: feature

**Your own lists are in Tasks**

![A camping checklist, part ticked](images/own-lists.jpg)

- **Packing lists, camping checklists and any other list you make with SirisAI** now show under **Your lists** in Tasks, once SirisAI is updated to 4.130.0 too.
- **Tick things off, add to a list or take something off it.** It's the same list SirisAI goes through with you out loud, so you can start on a speaker and finish on your phone.
- **Make a new one there.** A packing list starts with what your next trip needs.
- **Untick all** gets a list ready to use again. Deleting one, or taking something off, can be undone.
- Your shopping list and Apple Reminders stay as they are.

For the record: `/api/v1/tasks/lists/own` passes each change to SirisAI's hub (`/siris/hub/v1/lists/own`), which keeps the lists. SirisAI's own key to SirisOS isn't opened any further.
