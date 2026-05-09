from __future__ import annotations

import unittest

from hagstrust.vector import global_network_filter, same_game_filter


class VectorFilterTests(unittest.TestCase):
    def test_same_game_filter_stays_tenant_scoped(self) -> None:
        filters = same_game_filter("faceit", "cs2", "player1")

        self.assertEqual(filters["must"][0]["match"]["value"], "faceit")
        self.assertEqual(filters["must"][1]["match"]["value"], "cs2")
        self.assertEqual(filters["must_not"][0]["key"], "external_user_id")

    def test_global_filter_requires_explicit_opted_in_tenants(self) -> None:
        with self.assertRaises(ValueError):
            global_network_filter(())

    def test_global_filter_can_limit_games_and_exclude_source_account(self) -> None:
        filters = global_network_filter(
            opted_in_tenant_ids=("faceit", "riot"),
            game_keys=("cs2", "valorant"),
            exclude_account_key=("faceit", "cs2", "faceit", "player1"),
        )

        self.assertEqual(filters["must"][0]["match"]["any"], ["faceit", "riot"])
        self.assertEqual(filters["must"][1]["match"]["any"], ["cs2", "valorant"])
        self.assertEqual(filters["must_not"][0]["must"][3]["match"]["value"], "player1")


if __name__ == "__main__":
    unittest.main()
