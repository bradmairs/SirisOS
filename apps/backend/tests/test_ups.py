"""NEXT_VERSION: the UPS, read over the network from whatever it's plugged into."""

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from app import jobs
from app.entrypoint import app
from app.push import notifier
from app.ups import service as ups
from tests.test_hub import AUTH

URL = "/api/v1/ups"
VALUES = {"battery.charge": "100", "battery.runtime": "2796", "device.model": "Sample 900 AU", "ups.load": "11", "ups.realpower.nominal": "480",
          "input.voltage": "235.0", "ups.status": "OL"}


class Box:
    """A pretend NUT server on this machine."""

    def __init__(self) -> None:
        self.values, self.clients, self.error, self.names, self.asked = dict(VALUES), ["127.0.0.1"], None, ["ups"], []
        self.loop = asyncio.new_event_loop()
        ready = threading.Event()

        async def run() -> None:
            self.server = await asyncio.start_server(self.talk, "127.0.0.1", 0)
            self.port = self.server.sockets[0].getsockname()[1]
            ready.set()

        def work() -> None:
            self.loop.run_until_complete(run())
            self.loop.run_forever()

        threading.Thread(target=work, daemon=True).start()
        ready.wait(5)

    async def talk(self, reader, writer) -> None:
        while line := (await reader.readline()).decode().strip():
            self.asked.append(line)
            what = line.removeprefix("LIST ")
            rows = {"UPS": [f'UPS {n} "Description"' for n in self.names], "VAR": [f'VAR ups {k} "{v}"' for k, v in self.values.items()],
                    "CLIENT": [f"CLIENT ups {c}" for c in self.clients]}[what.split()[0]]
            writer.write((f"{self.error}\n" if self.error else "\n".join([f"BEGIN LIST {what}", *rows, f"END LIST {what}", ""])).encode())
            await writer.drain()
        writer.close()


@pytest.fixture
def box(monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_UPS_PATH", str(tmp_path / "ups.json"))
    ups.reset()
    b = Box()
    monkeypatch.setattr(ups, "PORT", b.port)
    yield b
    b.loop.call_soon_threadsafe(b.loop.stop)
    ups.reset()


def _check(now: float) -> list[str]:
    asyncio.run(ups.check(now))
    return [m["key"].split(":")[1] for m in ups.push_messages(now)]


def test_connecting_asks_it_first_and_only_ever_reads(box):
    client = TestClient(app)
    assert client.get(URL, headers=AUTH).json() == {"set_up": False, "cuts": []}
    assert client.get(URL).status_code == 401
    out = client.put(URL, json={"host": "127.0.0.1"}, headers=AUTH).json()
    assert out["answering"] and out["listening"] == ["127.0.0.1"]
    assert out["now"] == {"state": "mains", "low": False, "charging": False, "replace_battery": False, "overloaded": False, "model": "Sample 900 AU",
                          "charge": 100, "minutes_left": 46, "load": 11, "watts": 53, "volts": 235}
    assert all(q.startswith("LIST ") for q in box.asked)
    assert client.delete(URL, headers=AUTH).json() == {"set_up": False, "cuts": []}


@pytest.mark.parametrize("change, said", [({"names": []}, "no UPS plugged into it"), ({"error": "ERR ACCESS-DENIED"}, "won't let SirisOS look"),
                                          ({"error": "ERR DATA-STALE"}, "lost touch")])
def test_a_wrong_one_says_why_and_isnt_saved(box, change, said):
    vars(box).update(change)
    r = TestClient(app).put(URL, json={"host": "127.0.0.1"}, headers=AUTH)
    assert r.status_code == 422 and said in r.json()["detail"]
    assert not ups.load().get("host")


def test_an_address_that_isnt_one_is_never_asked(box):
    for host in ("a b", "http://nas/", "-x", "nas\nLIST"):
        assert TestClient(app).put(URL, json={"host": host}, headers=AUTH).status_code == 422
    assert not box.asked


def test_a_power_cut_from_start_to_finish(box):
    asyncio.run(ups.connect("127.0.0.1"))
    t = 1_800_000_000.0
    assert _check(t) == [] and ups.items() == []
    box.values |= {"ups.status": "OB DISCHRG", "battery.charge": "98"}
    assert _check(t + 30) == ["cut"]
    [item] = ups.items()
    assert item["severity"] == "urgent" and "98% charged, about 46 minutes left" in item["body"]
    assert not notifier.inbox_messages([item | {"id": "os:x"}])                       # one notification for it, not two
    ups.reset()                                                                      # SirisOS restarting part way is still the same cut
    box.values |= {"ups.status": "OB LB DISCHRG", "battery.charge": "12"}
    assert _check(t + 600) == ["cut", "low"]
    box.values |= {"ups.status": "OL CHRG", "battery.charge": "13"}
    assert _check(t + 750) == ["back"]
    [back] = ups.push_messages(t + 750)
    assert back["body"] == "It was out for 12 minutes. The battery got down to 12%."
    assert ups.items() == [] and _check(t + 750 + 3700) == []                          # old news
    assert ups.view(t + 800)["cuts"] == [{"start": "2027-01-15T08:00:30+00:00", "minutes": 12, "charge": 12}]


def test_not_answering_is_said_after_ten_minutes_and_isnt_a_power_cut(box):
    asyncio.run(ups.connect("127.0.0.1"))
    t = 1_800_000_000.0
    box.error = "ERR DATA-STALE"
    assert _check(t) == [] and _check(t + 590) == [] and _check(t + 601) == ["gone"]
    seen = ups.view(t + 601)
    assert not seen["answering"] and "USB cable" in seen["error"] and seen["cut"] is None and seen["now"]["charge"] == 100
    box.error = None
    assert _check(t + 700) == [] and ups.view()["answering"]


def test_a_worn_out_battery_is_said_once(box):
    asyncio.run(ups.connect("127.0.0.1"))
    box.values["ups.status"] = "OL RB"
    assert _check(1_800_000_000.0) == ["battery"]
    first = ups.push_messages(1_800_000_000.0)[0]["key"]
    asyncio.run(ups.check(1_800_090_000.0))
    assert ups.push_messages(1_800_090_000.0)[0]["key"] == first


def test_the_job_is_only_on_when_theres_a_ups(box):
    assert jobs._enabled()["ups"] is False  # noqa: SLF001
    asyncio.run(ups.connect("127.0.0.1"))
    assert jobs._enabled()["ups"] is True  # noqa: SLF001


def test_switching_the_job_off_part_way_doesnt_leave_the_alert_up(box, monkeypatch, tmp_path):
    monkeypatch.setenv("SIRISOS_JOBS_OFF_PATH", str(tmp_path / "off.json"))
    asyncio.run(ups.connect("127.0.0.1"))
    box.values["ups.status"] = "OB"
    assert _check(1_800_000_000.0) == ["cut"] and ups.items()
    jobs.switch("ups", False)
    assert ups.items() == [] and ups.push_messages(1_800_000_000.0) == []
