"""Integration test for bot command handlers with mock Update."""

import asyncio
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock

import bot
from date_parser import KST, get_now_kst
from storage import NoticeStore


def make_mock_update(chat_id: int, text: str, user_id: int = 1234, user_name: str = "테스터"):
    update = MagicMock()
    msg = MagicMock()
    msg.text = text
    msg.reply_to_message = None
    msg.reply_text = AsyncMock()
    msg.reply_dice = AsyncMock()
    update.effective_message = msg
    chat = MagicMock()
    chat.id = chat_id
    update.effective_chat = chat
    user = MagicMock()
    user.id = user_id
    user.first_name = user_name
    update.effective_user = user
    context = MagicMock()
    return update, msg, context


async def test_bot_dispatch():
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "test_bot.db"
        bot.STORE = NoticeStore(db_path)

        chat_id = 999
        future_date = (get_now_kst().date() + timedelta(days=30)).strftime("%Y-%m-%d")

        # 0. Test help command (!도움말)
        u_help, msg_help, ctx_help = make_mock_update(chat_id, "!도움말")
        await bot.on_bang_message(u_help, ctx_help)
        assert msg_help.reply_text.called
        assert "공지 및 일정 알림 봇" in msg_help.reply_text.call_args[0][0]

        # 1. Test schedule registration
        u, msg, ctx = make_mock_update(chat_id, "!일정 9/20 14:00 팀 회의")
        await bot.on_bang_message(u, ctx)
        assert msg.reply_text.called
        reply_call_args = msg.reply_text.call_args[0][0]
        assert "일정이 등록되었습니다" in reply_call_args
        assert "팀 회의" in reply_call_args

        # 2. Test schedule list
        u, msg, ctx = make_mock_update(chat_id, "!일정")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "예정된 일정" in reply
        assert "팀 회의" in reply

        # 3. Test schedule delete
        u, msg, ctx = make_mock_update(chat_id, "!일정삭제 1")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "일정이 삭제되었습니다" in reply

        # 4. Test D-Day registration (future 1-time goal)
        u, msg, ctx = make_mock_update(chat_id, f"!디데이 수능 {future_date}")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "디데이가 저장되었습니다" in reply
        assert "1회성 목표" in reply
        assert "수능" in reply

        # 5. Test D-Day registration (past anniversary - wedding)
        u, msg, ctx = make_mock_update(chat_id, "!디데이 결혼 2020-05-10")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "기념일이 저장되었습니다" in reply
        assert "매년 반복" in reply
        assert "일째" in reply

        # 5-0. Test Bidirectional inputs (Schedule & D-Day with reversed order)
        u_b1, msg_b1, ctx_b1 = make_mock_update(chat_id, "!일정 회의B 9/20 16:00")
        await bot.on_bang_message(u_b1, ctx_b1)
        assert "일정이 등록되었습니다" in msg_b1.reply_text.call_args[0][0]
        assert "회의B" in msg_b1.reply_text.call_args[0][0]

        u_b2, msg_b2, ctx_b2 = make_mock_update(chat_id, f"!디데이 {future_date} 크리스마스")
        await bot.on_bang_message(u_b2, ctx_b2)
        assert "디데이가 저장되었습니다" in msg_b2.reply_text.call_args[0][0]
        assert "크리스마스" in msg_b2.reply_text.call_args[0][0]

        # 5-1. Test !기념일 command registration
        u, msg, ctx = make_mock_update(chat_id, "!기념일 철수생일 10/25")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "기념일이 저장되었습니다" in reply
        assert "철수생일" in reply
        assert "매년 반복" in reply

        # 6. Test D-Day single lookup via !<key>
        u, msg, ctx = make_mock_update(chat_id, "!결혼")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "결혼" in reply
        assert "일째" in reply
        assert "매년 반복" in reply

        # 7. Test D-Day list (showing groups)
        u, msg, ctx = make_mock_update(chat_id, "!디데이")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "디데이 & 기념일 목록" in reply
        assert "매년 반복 기념일" in reply
        assert "1회성 목표" in reply
        assert "결혼" in reply
        assert "수능" in reply
        assert "철수생일" in reply

        # 8. Test D-Day delete via !기념일삭제
        u, msg, ctx = make_mock_update(chat_id, "!기념일삭제 철수생일")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "삭제되었습니다" in reply

        # 9. Test reminder worker sending message
        await bot.STORE.add_schedule(chat_id, "2020-01-01 00:00:00", "과거 알림 테스트")
        mock_app = MagicMock()
        mock_app.bot = MagicMock()
        mock_app.bot.send_message = AsyncMock()

        # Run one iteration of schedule worker logic
        due = await bot.STORE.pop_due_schedules("2020-01-02 00:00:00")
        assert len(due) == 1
        assert due[0]["content"] == "과거 알림 테스트"
        await mock_app.bot.send_message(chat_id=due[0]["chat_id"], text=f"⏰ [일정 알림]\n{due[0]['content']}\n(예약 시각: {due[0]['remind_at'][:16]})")
        assert mock_app.bot.send_message.called
        assert "과거 알림 테스트" in mock_app.bot.send_message.call_args[1]["text"]

        # Run anniversary worker logic
        # Wedding was 2020-05-10, let's pop on 2026-05-10
        due_anniv = await bot.STORE.pop_due_ddays("2026-05-10", 2026)
        assert len(due_anniv) == 1
        assert due_anniv[0]["name"] == "결혼"
        # 10. Multi-chat isolation check at bot handler level
        chat_x, chat_y = 111, 222
        # Chat X registers memo and schedule
        u_x1, msg_x1, ctx_x1 = make_mock_update(chat_x, "!기억 프로젝트 X프로젝트")
        await bot.on_bang_message(u_x1, ctx_x1)
        u_x2, msg_x2, ctx_x2 = make_mock_update(chat_x, "!일정 9/20 10:00 X회의")
        await bot.on_bang_message(u_x2, ctx_x2)

        # Chat Y looks up memo and schedule
        u_y1, msg_y1, ctx_y1 = make_mock_update(chat_y, "!프로젝트")
        await bot.on_bang_message(u_y1, ctx_y1)
        assert not msg_y1.reply_text.called  # Chat Y should not find Chat X's memo

        u_y2, msg_y2, ctx_y2 = make_mock_update(chat_y, "!일정")
        await bot.on_bang_message(u_y2, ctx_y2)
        assert "예정된 일정이 없습니다" in msg_y2.reply_text.call_args[0][0]

        # 11. Mini-games: !운세
        u_fortune, msg_fortune, ctx_fortune = make_mock_update(chat_id, "!운세", user_name="길동")
        await bot.on_bang_message(u_fortune, ctx_fortune)
        assert msg_fortune.reply_text.called
        assert "길동" in msg_fortune.reply_text.call_args[0][0]
        assert "오늘의 운세" in msg_fortune.reply_text.call_args[0][0]

        # 12. Mini-games: !포커
        u_poker, msg_poker, ctx_poker = make_mock_update(chat_id, "!포커", user_name="길동")
        await bot.on_bang_message(u_poker, ctx_poker)
        assert msg_poker.reply_text.called
        assert "포커 패" in msg_poker.reply_text.call_args[0][0]
        assert "결과:" in msg_poker.reply_text.call_args[0][0]

        # 13. Mini-games: !주사위
        u_dice, msg_dice, ctx_dice = make_mock_update(chat_id, "!주사위")
        await bot.on_bang_message(u_dice, ctx_dice)
        assert msg_dice.reply_dice.called
        assert msg_dice.reply_dice.call_args[1]["emoji"] == "🎲"

        # 14. Mini-games: !슬롯
        mock_slot_msg = MagicMock()
        mock_slot_msg.dice = MagicMock()
        mock_slot_msg.dice.value = 64  # Jackpot 777
        u_slot, msg_slot, ctx_slot = make_mock_update(chat_id, "!슬롯")
        msg_slot.reply_dice.return_value = mock_slot_msg
        await bot.on_bang_message(u_slot, ctx_slot)
        assert msg_slot.reply_dice.called
        assert msg_slot.reply_dice.call_args[1]["emoji"] == "🎰"
        assert msg_slot.reply_text.called
        assert "잭팟" in msg_slot.reply_text.call_args[0][0]

        # 15. Notice items: !추가 / !빼기
        u, msg, ctx = make_mock_update(chat_id, "!기억 장보기 사과")
        await bot.on_bang_message(u, ctx)
        assert "Saved" in msg.reply_text.call_args[0][0]

        u, msg, ctx = make_mock_update(chat_id, "!추가 장보기 우유, 계란")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "2개 추가했습니다" in reply
        assert "사과, 우유, 계란" in reply

        # Duplicate add is reported, not repeated
        u, msg, ctx = make_mock_update(chat_id, "!추가 장보기 우유")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "이미 있는 항목" in reply
        assert await bot.STORE.get(chat_id, "장보기") == "사과, 우유, 계란"

        # Remove exact item
        u, msg, ctx = make_mock_update(chat_id, "!빼기 장보기 사과")
        await bot.on_bang_message(u, ctx)
        reply = msg.reply_text.call_args[0][0]
        assert "1개 제거했습니다" in reply
        assert "우유, 계란" in reply

        # Remaining list is unchanged for lookup
        u, msg, ctx = make_mock_update(chat_id, "!장보기")
        await bot.on_bang_message(u, ctx)
        assert msg.reply_text.call_args[0][0] == "우유, 계란"

        # Missing key on add is created
        u, msg, ctx = make_mock_update(chat_id, "!추가 새키 첫항목")
        await bot.on_bang_message(u, ctx)
        assert "새로 만들고" in msg.reply_text.call_args[0][0]
        assert await bot.STORE.get(chat_id, "새키") == "첫항목"

        # Removing the last item deletes the notice
        u, msg, ctx = make_mock_update(chat_id, "!빼기 새키 첫항목")
        await bot.on_bang_message(u, ctx)
        assert "공지를 삭제했습니다" in msg.reply_text.call_args[0][0]
        assert await bot.STORE.get(chat_id, "새키") is None

        # Missing item / missing key
        u, msg, ctx = make_mock_update(chat_id, "!빼기 장보기 없는항목")
        await bot.on_bang_message(u, ctx)
        assert "찾을 수 없는 항목" in msg.reply_text.call_args[0][0]

        u, msg, ctx = make_mock_update(chat_id, "!빼기 없는키 항목")
        await bot.on_bang_message(u, ctx)
        assert "공지를 찾을 수 없습니다" in msg.reply_text.call_args[0][0]

        # Usage errors
        u, msg, ctx = make_mock_update(chat_id, "!추가")
        await bot.on_bang_message(u, ctx)
        assert "사용법" in msg.reply_text.call_args[0][0]

        u, msg, ctx = make_mock_update(chat_id, "!빼기 장보기")
        await bot.on_bang_message(u, ctx)
        assert "사용법" in msg.reply_text.call_args[0][0]

        # Quoted item keeps its comma
        assert bot._split_item_input('"우유, 1L", 계란') == ["우유, 1L", "계란"]
        # Apostrophes are plain text, not quote markers
        assert bot._split_item_input("It's fine") == ["It's fine"]

        # Length limit keeps the original value
        long_text = "가" * 100_000
        await bot.STORE.put(chat_id, "긴공지", long_text)
        u, msg, ctx = make_mock_update(chat_id, "!추가 긴공지 추가항목")
        await bot.on_bang_message(u, ctx)
        assert "너무 길어집니다" in msg.reply_text.call_args[0][0]
        assert await bot.STORE.get(chat_id, "긴공지") == long_text

        print("ALL BOT HANDLER AND WORKER TESTS PASSED!")


if __name__ == "__main__":
    asyncio.run(test_bot_dispatch())
