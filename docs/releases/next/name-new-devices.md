kind: fix

**Name it on a new device names it in UniFi**

- **Name it now asks for a name.** Before, it sent no name, so SirisAI quietly used the device's hostname and the card closed.
- **The name goes to UniFi**, and the card closes only once it's there. If UniFi refuses, the card stays, says why, and keeps what you typed.
- **Any other device:** the pencil in Network watch (Smart home) names it in UniFi too, including ones where you'd pressed Name it already. New devices listed there have the pencil as well.
- A label you'd given a device before stays as it is. Open its pencil and press Save to send it to UniFi.
- Gateways, switches and access points keep a label in SirisOS only.
- Needs the SirisAI that came out with it, and a UniFi API key whose admin can edit the network.

![Naming a new device on its card](images/name-new-devices.jpg)

For the record: `PATCH /api/v1/netwatch/{id}` sends a client's `label` to SirisAI's `POST /siris/hub/v1/network/{mac}/name`. Not tried on a real UniFi console before release.
