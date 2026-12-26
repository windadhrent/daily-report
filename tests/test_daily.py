import unittest

import daily
from app.report import official as o


def fut(code, who, lo, sh, d="20261224"):
    return {"Date": d, "ContractCode": code, "Item": who, "OpenInterest(Long)": str(lo), "OpenInterest(Short)": str(sh)}


class Official(unittest.TestCase):
    def test_inst_1218_same_as_wantgoo(self):
        raw = {"data": [["自營商(自行買賣)", "", "", "2,938,250,823"], ["自營商(避險)", "", "", "-1,156,898,395"],
                        ["投信", "", "", "-1,082,472,535"], ["外資及陸資(不含外資自營商)", "", "", "20,770,858,207"],
                        ["外資自營商", "0", "0", "0"], ["合計", "", "", "21,469,738,100"]]}
        self.assertEqual(o.inst(raw), {"foreign": 207.71, "trust": -10.82, "dealer": 17.81, "total": 214.7})

    def test_margin_1218(self):
        got = o.margin({"tables": [{"data": [["融資金額(仟元)", "", "", "", "424,526,530", "421,964,389"]]}]})
        self.assertEqual(got["balance"], 4219.64)
        self.assertAlmostEqual(got["change"], -25.62, places=2)

    def test_futures_gap_leaves_change_blank(self):
        h = {"20261222": [100, 200]}
        row = [fut("臺股期貨", "外資及陸資", 110, 230)]
        days = ["20261222", "20261223", "20261224"]
        self.assertIsNone(o.futures(row, days, h)[0]["net_chg"])
        h["20261223"] = [105, 210]
        r = o.futures(row, days, h)[0]
        self.assertEqual((r["long_chg"], r["short_chg"], r["net"], r["net_chg"]), (5, 20, -120, -15))

    def test_backfill_only_missing(self):
        h = {"20261222": [1, 2]}
        days = ["20261224", "20261223", "20261222"]
        need = o.lacking(days, h)
        self.assertEqual(need, ["20261223"])
        row = {"institutional_investors": "外資", "long_open_interest_balance_volume": 6379, "short_open_interest_balance_volume": 104982}
        o.backfill([{**row, "date": "2026-12-22"}, {**row, "date": "2026-12-23"},
                    {**row, "date": "2026-12-23", "institutional_investors": "投信"}], need, h)
        self.assertEqual(h, {"20261222": [1, 2], "20261223": [6379, 104982]})

    def test_retail(self):
        f = [fut("微型臺指期貨", w, a, b) for w, a, b in (("自營商", 10, 40), ("投信", 0, 0), ("外資及陸資", 20, 5))]
        d = [{"Date": "20261224", "Contract": "TMF", "TradingSession": s, "ContractMonth(Week)": m, "OpenInterest": v}
             for s, m, v in (("一般", "202701", "80"), ("一般", "202702", "20"), ("盤後", "202701", "-"), ("一般", "202701/202702", "-"))]
        self.assertEqual(o.retail(f, d, "微型臺指期貨", "TMF"), {"long": 70, "short": 55, "ratio": 15.0})
        d[0]["Date"] = "20261223"
        with self.assertRaises(ValueError):
            o.retail(f, d, "微型臺指期貨", "TMF")

    def test_all_sources_down(self):
        self.assertEqual(o.build(dict.fromkeys(o.URLS), {}), {})


class Message(unittest.TestCase):
    def test_missing_listed(self):
        m = daily.missing({"markets": [{"name": "標普 500", "price": None}], "sectors": {}}, False)
        self.assertIn("標普 500", m)
        self.assertIn("存股規則", m)
        self.assertIn("外資期貨", m)
        msgs = daily.messages("https://a/x.png", "https://a/x.jpg", {"generated_at": "2026-12-26T07:30:00", "missing": m})
        self.assertIn("沒抓到", msgs[0]["text"])
        self.assertEqual(msgs[1]["originalContentUrl"], "https://a/x.png")


if __name__ == "__main__":
    unittest.main()
