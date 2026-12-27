# VTU internship alerts

Checks the VTU internship portal about every 15 minutes and sends new matching listings to Telegram: one message for free and stipend internships, another for ones that charge a fee. Listings you can't apply to (company under scrutiny, applications closed or deadline over) are left out. No login to the portal is used.

## Setup

1. **Make the Telegram bot.** In Telegram, message `@BotFather`, send `/newbot` and copy the bot token. Then open your new bot and press **Start**, or it won't be able to message you.
2. **Get your chat ID.** Message `@userinfobot` and copy the number it gives you. To alert more than one person, each of them does this and also presses **Start** on your bot.
3. **Create a public GitHub repository.** Public matters: Actions minutes are free there, while a private repository's monthly allowance would run out at this frequency. Your token is not visible in it.
4. **Add the script.** Upload `vtu_alert.py` to the top level of the repository.
5. **Add the schedule.** Choose *Add file > Create new file*, type `.github/workflows/alert.yml` as the name, paste in the contents of `alert.yml` and commit.
6. **Add the secrets.** Under *Settings > Secrets and variables > Actions*, add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. For several people, separate the IDs with commas: `111111111,222222222`. Never put the token in the code.
7. **Start it.** Open *Actions > VTU internship alerts > Run workflow*. The first run takes a few minutes and ends with a "VTU alerts are on" message.

## Changing what you're alerted about

Edit the SETTINGS block at the top of `vtu_alert.py`: fee limit, title keywords, excluded words, work mode and city. Changes apply to listings posted after that.

## If something goes wrong

- **A run is red in the Actions tab:** open it and read the last line. "chat not found" means the chat ID is wrong or you haven't pressed Start on the bot. "Could not read portal page" on every run means the portal is refusing GitHub's servers.
- **One person gets alerts and another doesn't:** the run stays green but shows a warning saying which ID in the list failed. Usually that person hasn't pressed Start on the bot.
- **Start over:** delete `seen.json` and run the workflow again.
- **Run it on your own computer:** set the two secrets as environment variables and run `python vtu_alert.py`.