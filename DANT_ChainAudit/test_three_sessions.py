"""Exercise the Step 12a boundary without loading lab recordings or saving any real decisions."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from three_sessions import ThreeSessions, read_rows


class ThreeSessionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.review = ThreeSessions(self.root / "Units.csv", self.root / "runs", self.root)
        self.review.units.write_text(
            "RatName,Region,UnitName,SessionName,ClusterID\n"
            "One,M2,a,20260101,7\nOne,M2,b,20260105,7\nOne,M2,c,20260121,7\nOne,M2,other,20260120,7\n"
        )
        self.review.sessions.write_text(
            "RatName,Position,DANTSession,Date,DaysFromA\n"
            "One,A,1,20260101,0\nOne,B,5,20260105,4\nOne,C,18,20260121,20\n"
        )
        self.review.source.write_text(
            "RatName,ClusterID,UnitID_A,UnitID_B,UnitID_C,SessionA,SessionB,SessionC,DateA,DateB,DateC,"
            "Eligible,DANT_ID,Bayes_AB,Bayes_AC,Bayes_BC,AssignmentIntact\n"
            "One,7,a,b,c,1,5,18,20260101,20260105,20260121,True,52,0.97,,0.89,True\n"
        )

    def opened(self):
        data = self.review.call("three-list", {})
        self.assertEqual(data["rows"][0]["scores"], [0.97, None, 0.89])
        self.assertEqual(data["rows"][0]["units"], ["a", "b", "c"])
        q = dict(rat="One", cluster="7", version=data["version"])
        with patch("three_sessions.load_evidence", return_value={"7": {}}) as load:
            self.review.call("three-detail", q)
            self.assertEqual(list(load.call_args.args[2].UnitName), ["a", "b", "c"])
        return q

    def test_no_outside_cluster_or_wrong_date(self):
        q = self.opened()
        with self.assertRaises(ValueError):
            self.review.call("three-detail", dict(q, cluster="77"))
        self.review.source.write_text(self.review.source.read_text().replace("20260105", "20260106"))
        with self.assertRaises(ValueError):
            self.review.call("three-list", {})
        self.assertFalse(self.review.output.exists())

    def test_resume_clear_and_stale_vote(self):
        q = self.opened()
        self.assertFalse(self.review.output.exists())
        result = self.review.call("three-vote", dict(q, decision="Hold"))
        with self.assertRaisesRegex(ValueError, "another tab"):
            self.review.call("three-vote", dict(q, decision="Keep"))
        other = ThreeSessions(self.review.units, self.review.runs, self.root)
        self.assertEqual(other.call("three-list", {})["rows"][0]["decision"], "Hold")
        self.review.call("three-vote", dict(q, version=result["version"], decision="Pending"))
        row = read_rows(self.review.output.read_bytes())[0]
        self.assertEqual((row["Decision"], row["DecidedUTC"]), ("Pending", ""))

    def test_incompatible_export_is_preserved(self):
        q = self.opened()
        self.review.call("three-vote", dict(q, decision="Keep"))
        stale = self.review.output.read_text().replace("a,b,c", "a,b,other")
        self.review.output.write_text(stale)
        with self.assertRaisesRegex(ValueError, "preserved"):
            self.review.call("three-list", {})
        self.assertEqual(stale, self.review.output.read_text())

    def test_changed_assignment_blocks_keep(self):
        q = self.opened()
        log, identity = self.review.logs["One"]
        log.parent.mkdir(parents=True)
        content = json.dumps(dict(membership=identity, actions=[dict(action="detach", unit="b", to=None)]))
        log.write_text(content)
        with self.assertRaisesRegex(ValueError, "chain changed"):
            self.review.call("three-vote", dict(q, decision="Keep"))
        self.assertFalse(self.review.output.exists())
        self.assertEqual(log.read_text(), content)


if __name__ == "__main__":
    unittest.main()
