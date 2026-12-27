kind: feature

**Receipts you photograph are found in Apple Photos each night and filed, and the photos can go once they're safely in.**

- **Needs SirisOS app 0.29.0 and the SirisAI that came out with it.** Turn it on in the app: Settings, Receipts from Photos.
- **What goes where:** fuel, servicing, parts, rego and insurance go in the car logbook, with the litres for fuel. Everything else is kept in Receipts, what you bought goes in Things with its warranty, and Tax claims offers it.
- **Nothing is added twice.** If the purchase is there already, your entry is given the receipt and nothing you typed changes.
- **A photo may only go when it's surely in.** SirisOS looks each time: the entry has to be there, and the picture kept with it has to read back exactly as your phone sent it. Anything unsure stays in Photos, and the list says why.
- **In the morning** a notification says what was filed. Tap it to delete the photos.
- **See it all** on Life Admin, under From your photos.

![From your photos, on Life Admin](images/photo-receipts.jpg)

**For the record**

- `app/photo_receipts/`: `POST /api/v1/photo-receipts` takes a photo, a job (Receipts from photos, on the Jobs page) reads and files it through SirisAI's `POST /siris/documents/receipts/photo`, and `GET /api/v1/photo-receipts/phone` answers with the photos that may go, each checked as it's asked. The same amount in the car logbook two or three days off is only a maybe, so that photo stays.
