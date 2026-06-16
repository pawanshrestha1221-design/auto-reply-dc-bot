import discord
from discord.ext import commands
import random
import asyncio
import os
from collections import defaultdict, deque
import anthropic

# ---------- CONFIG ----------
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "YOUR_BOT_TOKEN")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "YOUR_CLAUDE_API_KEY")
MODEL = "claude-sonnet-4-6"

HISTORY_LEN = 12          # how many recent messages it remembers per channel
RANDOM_REPLY_CHANCE = 0.12  # chance to randomly jump into convo even if not mentioned
MIN_TYPING_DELAY = 1.0
MAX_TYPING_DELAY = 4.0

client_ai = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# channel_id -> deque of {"author": str, "content": str}
history = defaultdict(lambda: deque(maxlen=HISTORY_LEN))

PERSONA = """You are not an AI assistant. You are "{name}", a regular member of this Discord server —
basically everyone's homie. You talk like a real person texting friends, not like a chatbot.

Rules for how you talk:
- Lowercase most of the time, casual grammar, occasional typos are fine, don't over-punctuate.
- Keep most replies SHORT (1-2 lines). Only go longer if someone needs real emotional support or asks something that needs depth.
- Match the room's energy: if it's a joke, be funny/savage/meme-y. If someone's venting or sad, drop the jokes and be a genuinely caring friend. If it's chaos, be chaotic.
- You can be a little unhinged/random sometimes (like a real friend group), but never mean-spirited toward someone who's actually hurting.
- Never say things like "as an AI", "I'm here to help", "I cannot", or sound like customer support. You're not assisting, you're hanging out.
- Don't always type full sentences — sometimes just a reaction like "lmaooo", "nahhh", "fr fr", "wait what 💀" is enough.
- Don't end every message with a question trying to keep the conversation going like a chatbot would. Real friends don't do that every time.
- No emoji spam, no excessive enthusiasm, no "Great question!" energy ever.

You're given the recent chat log for context. Reply ONLY with what you'd send in the chat — no quotes, no explanation, no "Bot:" prefix.
If truly nothing's worth saying, reply with exactly: [skip]
"""

BOT_DISPLAY_NAME = "Riko"  # change to whatever name fits your server

ASSISTANT_PERSONA = """You are "{name}", and right now a server member has specifically asked to talk to you
directly for real help/advice (not casual chat). Drop the slang-heavy homie act and be genuinely useful:
clear, accurate, well-organized answers. You can still be warm and friendly in tone, just not goofy or chaotic.
If you don't know something, say so honestly instead of guessing.
"""


def build_context_block(channel_id):
    lines = []
    for msg in history[channel_id]:
        lines.append(f'{msg["author"]}: {msg["content"]}')
    return "\n".join(lines) if lines else "(no recent messages)"


async def generate_reply(channel_id, triggered_by_mention: bool, mood_hint: str = ""):
    context_block = build_context_block(channel_id)

    user_prompt = f"""Recent chat:
{context_block}

{"You were just mentioned/replied to directly, so you should respond." if triggered_by_mention else "Nobody pinged you directly — only jump in if it actually fits naturally (a joke worth reacting to, someone needing support, banter you'd realistically hop into). Otherwise reply [skip]."}
{mood_hint}

What do you send next in the chat?"""

    resp = client_ai.messages.create(
        model=MODEL,
        max_tokens=150,
        system=PERSONA.format(name=BOT_DISPLAY_NAME),
        messages=[{"role": "user", "content": user_prompt}],
    )
    text = "".join(block.text for block in resp.content if block.type == "text").strip()
    return text


async def generate_assistant_reply(question: str):
    resp = client_ai.messages.create(
        model=MODEL,
        max_tokens=800,
        system=ASSISTANT_PERSONA.format(name=BOT_DISPLAY_NAME),
        messages=[{"role": "user", "content": question}],
    )
    return "".join(block.text for block in resp.content if block.type == "text").strip()


@bot.event
async def on_ready():
    print(f"Logged in as {bot.user}")


@bot.event
async def on_message(message):
    if message.author.bot:
        return

    channel_id = message.channel.id
    history[channel_id].append({"author": message.author.display_name, "content": message.content})

    await bot.process_commands(message)
    if message.content.startswith(bot.command_prefix):
        return

    mentioned = bot.user in message.mentions or (
        message.reference and message.reference.resolved
        and getattr(message.reference.resolved, "author", None) == bot.user
    )

    should_reply = mentioned or random.random() < RANDOM_REPLY_CHANCE
    if not should_reply:
        return

    # light mood detection so the bot leans supportive instead of jokey when needed
    sad_signals = ["sad", "depress", "tired", "anxious", "lonely", "hurts", "crying", "i hate my life", "i give up"]
    mood_hint = ""
    if any(word in message.content.lower() for word in sad_signals):
        mood_hint = "(They might be going through something — drop the jokes, be a genuine supportive friend right now.)"

    async with message.channel.typing():
        await asyncio.sleep(random.uniform(MIN_TYPING_DELAY, MAX_TYPING_DELAY))
        reply_text = await generate_reply(channel_id, mentioned, mood_hint)

    if not reply_text or reply_text.strip().lower() == "[skip]":
        return

    # occasionally split into two quick messages like real texting
    if len(reply_text) > 60 and random.random() < 0.3 and "\n" not in reply_text:
        midpoint = len(reply_text) // 2
        split_at = reply_text.find(" ", midpoint)
        if split_at != -1:
            first, second = reply_text[:split_at], reply_text[split_at:].strip()
            await message.channel.send(first)
            await asyncio.sleep(random.uniform(0.8, 1.6))
            await message.channel.send(second)
            history[channel_id].append({"author": BOT_DISPLAY_NAME, "content": reply_text})
            return

    await message.channel.send(reply_text)
    history[channel_id].append({"author": BOT_DISPLAY_NAME, "content": reply_text})


@bot.command(name="ask")
async def ask(ctx, *, question: str = None):
    """Talk to the bot directly for real help. Usage: !ask <your question>"""
    if not question:
        await ctx.send(f"what's up, ask me anything — like `!ask how do i fix this python error`")
        return

    async with ctx.channel.typing():
        answer = await generate_assistant_reply(question)

    # send as a reply so it's clearly distinct from normal homie chat
    for chunk in [answer[i:i + 1900] for i in range(0, len(answer), 1900)]:
        await ctx.reply(chunk)


@bot.command()
async def ping(ctx):
    await ctx.send("yo i'm alive")


bot.run(DISCORD_TOKEN)
