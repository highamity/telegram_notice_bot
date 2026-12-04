"""Unit test for storage.py schedule and dday additions."""

import asyncio
import tempfile
from pathlib import Path

from storage import NoticeStore


async def test_storage():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test.db"
        store = NoticeStore(db_path)

        # 1. Test notice (regression check)
        await store.put(123, "회식", "금요일 7시")
        val = await store.get(123, "회식")
        assert val == "금요일 7시"
        keys = await store.list_keys(123)
        assert keys == ["회식"]

        # 2. Test schedules
        sid1 = await store.add_schedule(123, "2026-09-20 14:00:00", "회의")
        sid2 = await store.add_schedule(123, "2026-09-21 09:00:00", "출장")
        sid_other = await store.add_schedule(456, "2026-09-20 14:00:00", "다른방")

        upcoming = await store.list_upcoming_schedules(123)
        assert len(upcoming) == 2
        assert upcoming[0]["id"] == sid1
        assert upcoming[0]["content"] == "회의"

        # pop_due_schedules
        due = await store.pop_due_schedules("2026-09-20 15:00:00")
        assert len(due) == 2  # sid1 and sid_other
        assert {d["id"] for d in due} == {sid1, sid_other}

        # After pop, sid1 should not be pending
        upcoming2 = await store.list_upcoming_schedules(123)
        assert len(upcoming2) == 1
        assert upcoming2[0]["id"] == sid2

        # Delete schedule
        del_ok = await store.delete_schedule(123, sid2)
        assert del_ok is True
        assert len(await store.list_upcoming_schedules(123)) == 0

        # 3. Test ddays and anniversaries
        await store.put_dday(123, "결혼", "2020-05-10", repeat_yearly=1)
        await store.put_dday(123, "수능", "2026-11-19", repeat_yearly=0)
        target_val = await store.get_dday(123, "결혼")
        assert target_val is not None
        assert target_val["target_date"] == "2020-05-10"
        assert target_val["repeat_yearly"] == 1

        ddays = await store.list_ddays(123)
        assert len(ddays) == 2
        assert ddays[0]["name"] == "결혼"

        # Overwrite
        await store.put_dday(123, "수능", "2026-11-20", repeat_yearly=0)
        updated = await store.get_dday(123, "수능")
        assert updated is not None and updated["target_date"] == "2026-11-20"

        # Test pop_due_ddays
        # Wedding (2020-05-10, repeat_yearly=1) on 2026-05-10 -> should pop
        due_ddays = await store.pop_due_ddays("2026-05-10", 2026)
        assert len(due_ddays) == 1
        assert due_ddays[0]["name"] == "결혼"
        # Second call in same year should not pop again
        due_again = await store.pop_due_ddays("2026-05-10", 2026)
        assert len(due_again) == 0
        # Next year 2027-05-10 -> should pop
        due_next_year = await store.pop_due_ddays("2027-05-10", 2027)
        assert len(due_next_year) == 1

        # Delete
        del_dday_ok = await store.delete_dday(123, "수능")
        assert del_dday_ok is True
        assert len(await store.list_ddays(123)) == 1

        # 4. Append / remove notice items
        await store.put(123, "장보기", "사과")
        res = await store.append_items(123, "장보기", ["우유"])
        assert res["created"] is False
        assert res["added"] == ["우유"]
        assert res["skipped"] == []
        assert res["value"] == "사과, 우유"

        # Whitespace-insensitive duplicate is skipped
        res = await store.append_items(123, "장보기", ["  우유 "])
        assert res["added"] == []
        assert res["skipped"] == ["우유"]
        assert await store.get(123, "장보기") == "사과, 우유"

        # Multiple items at once, comma format kept
        res = await store.append_items(123, "장보기", ["계란", "두부"])
        assert res["value"] == "사과, 우유, 계란, 두부"

        # Missing key is created
        res = await store.append_items(123, "신규", ["하나", "둘"])
        assert res["created"] is True
        assert res["value"] == "하나, 둘"

        # Exact removal (whitespace tolerated)
        res = await store.remove_items(123, "장보기", ["사과"])
        assert res["removed"] == ["사과"]
        assert res["missing"] == []
        assert res["deleted"] is False
        assert res["value"] == "우유, 계란, 두부"

        # Partial match must not remove
        res = await store.remove_items(123, "장보기", ["우유 1개"])
        assert res["removed"] == []
        assert res["missing"] == ["우유 1개"]
        assert res["value"] == "우유, 계란, 두부"

        # Whitespace variant removes the stored item
        res = await store.remove_items(123, "장보기", ["  우유  "])
        assert res["removed"] == ["우유"]
        assert res["value"] == "계란, 두부"

        # Unknown key on remove
        assert await store.remove_items(123, "없는키", ["x"]) is None

        # Multi-line notices keep newline format
        await store.put(123, "할일", "청소\n빨래")
        res = await store.append_items(123, "할일", ["설거지"])
        assert res["value"] == "청소\n빨래\n설거지"
        res = await store.remove_items(123, "할일", ["빨래"])
        assert res["value"] == "청소\n설거지"

        # Removing the last item deletes the key
        res = await store.remove_items(123, "신규", ["하나", "둘"])
        assert res["deleted"] is True
        assert res["value"] is None
        assert await store.get(123, "신규") is None

        # Chats stay isolated
        res = await store.append_items(999, "장보기", ["양파"])
        assert res["created"] is True
        assert res["value"] == "양파"
        assert await store.get(123, "장보기") == "계란, 두부"

        # Length limit is enforced
        long_text = "가" * 100_000
        await store.put(123, "긴공지", long_text)
        res = await store.append_items(123, "긴공지", ["추가"])
        assert res["too_long"] is True
        assert res["added"] == []
        assert await store.get(123, "긴공지") == long_text

        print("ALL STORAGE TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(test_storage())
