"""The Connect window (was "Join a game") and hosting on archipelago.gg: the room link gives the address
(2026-12-03). The 'internet' is made up: worlds._get serves fixed answers."""
import json
import unittest

import helpers
from helpers import run_page
import worlds


class RoomLinks(unittest.TestCase):
    def serve(self, port):
        old = worlds._get
        self.addCleanup(setattr, worlds, "_get", old)
        asked = []

        def fake(url, timeout=30, accept=None):
            asked.append(url)
            return json.dumps({"last_port": port, "players": []}).encode()
        worlds._get = fake
        return asked

    def test_a_room_link_gives_the_address_and_is_remembered(self):
        asked = self.serve(54321)
        api = helpers.make_api()
        r = api.host_room("https://archipelago.gg/room/AbCdEf123")
        self.assertEqual(r, {"address": "archipelago.gg:54321"})
        self.assertIn("https://archipelago.gg/api/room_status/AbCdEf123", asked)
        self.assertEqual(api._settings["host_room"], "https://archipelago.gg/room/AbCdEf123")
        self.assertEqual(api._settings["join_address"], "https://archipelago.gg/room/AbCdEf123")  # Connect uses it too
        self.assertEqual(api.host_state()["room_link"], "https://archipelago.gg/room/AbCdEf123")

    def test_a_sleeping_room_says_to_wake_it(self):
        self.serve(0)
        api = helpers.make_api()
        r = api.host_room("https://archipelago.gg/room/Sleepy")
        self.assertIn("isn't running right now", r["error"])
        self.assertNotEqual(api._settings.get("host_room"), "https://archipelago.gg/room/Sleepy")  # not remembered

    def test_something_that_isnt_a_room_link(self):
        r = helpers.make_api().host_room("archipelago.gg:38281")
        self.assertIn("isn't a room link", r["error"])


@unittest.skipUnless(helpers.EDGE, "Microsoft Edge isn't installed")
class Page(unittest.TestCase):
    def test_connect_window_names_and_explanation(self):
        r = run_page("""async function TEST() {
          await pick("hk"); $("join-open").click(); await step(300);
          const sub = document.querySelector("#join .modal-sub"), cs = getComputedStyle(sub);
          const title = getComputedStyle($("join-title"));
          return { button: $("join-open").textContent, title: $("join-title").textContent, sub: sub.textContent,
                   italic: cs.fontStyle, subSize: parseFloat(cs.fontSize), titleSize: parseFloat(title.fontSize),
                   right_under_title: sub.previousElementSibling.contains($("join-title")),
                   placeholder: $("j-addr").placeholder }; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertEqual(r["button"], "Connect")
        self.assertEqual(r["title"], "Connect to a game")
        self.assertIn("already been generated", r["sub"])
        self.assertEqual(r["italic"], "italic")
        self.assertLess(r["subSize"], 15)
        self.assertTrue(r["right_under_title"])
        self.assertNotIn("archipelago.gg:38281", r["placeholder"])
        self.assertIn("localhost:38281", r["placeholder"])

    def test_host_room_link_shows_the_address(self):
        r = run_page("""async function TEST() {
          const players = { players: [], dupes: [], files: [], game_file: "AP_1.zip", running: false, port: 38281,
                            leftover: false, room_link: "https://archipelago.gg/room/Saved" };
          pywebview.api.host_state = async () => players;
          pywebview.api.host_room = async link => link.endsWith("Good") ? { address: "archipelago.gg:54321" }
                                                                         : { error: "That room isn't running right now." };
          $("host-open").click(); await step(300);
          const prefilled = $("h-room").value;
          $("h-room").value = "https://archipelago.gg/room/Good"; await $("h-room-check").onclick(); await step(50);
          const good = $("h-room-info").innerText;
          $("h-room").value = "https://archipelago.gg/room/Asleep"; await $("h-room-check").onclick(); await step(50);
          const asleep = $("h-room-info").innerText, errStyled = !!$("h-room-info").querySelector(".status.err");
          return { prefilled, good, asleep, errStyled }; }""", {"hk": helpers.hand_made_forms()["hk"]})
        self.assertEqual(r["prefilled"], "https://archipelago.gg/room/Saved")
        self.assertIn("archipelago.gg:54321", r["good"])
        self.assertIn("isn't running", r["asleep"])
        self.assertTrue(r["errStyled"])


if __name__ == "__main__":
    unittest.main()
