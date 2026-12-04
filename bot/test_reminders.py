import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import db, catalog, reminders


class ReminderTest(unittest.IsolatedAsyncioTestCase):
    async def test_visits(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(db,"DB_PATH",tmp+"/db"), patch.object(catalog,"shop",AsyncMock(return_value={"manager":"@max_realt"})):
            await reminders.init()
            bot=AsyncMock()
            t=1000000
            for uid in range(1,6):
                await reminders.event(uid,"browse",t)
            await reminders.event(1,"cart",t+100)
            await reminders.event(2,"cart",t)
            await reminders.event(2,"ordered",t+5)
            await reminders.event(2,"browse",t+10)
            await reminders.event(3,"off",t)
            await reminders.event(4,"cart",t)
            await reminders.event(4,"browse",t+20)
            await reminders.init()
            await reminders.deliver(bot,t+3599)
            bot.send_message.assert_not_called()
            await reminders.deliver(bot,t+3601)
            self.assertEqual(bot.send_message.call_args.args[0],5)
            self.assertEqual(bot.send_message.call_args.kwargs["reply_markup"].inline_keyboard[0][0].url,"https://t.me/max_realt")
            await reminders.deliver(bot,t+3701)
            calls={c.args[0]:c.args[1] for c in bot.send_message.call_args_list}
            self.assertEqual(set(calls),{1,4,5})
            self.assertIn("корзине",calls[1])
            self.assertIn("менеджеру",calls[4])
            await reminders.event(1,"cart",t+3800)
            await reminders.deliver(bot,t+8000)
            self.assertEqual(bot.send_message.call_count,3)
