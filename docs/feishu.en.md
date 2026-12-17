# Setting up the bot in Feishu / Lark

English · [中文](feishu.md)

MAGI needs one custom app in Feishu (or Lark, the international version) to act as its bot. A second app for the digest bot, EVA-02, is optional. Follow the steps in order; it takes about ten minutes. Lark uses the same menu names, at [open.larksuite.com/app](https://open.larksuite.com/app).

> **Easiest: do this with `init` running.** In step 2 the wizard connects your app to Feishu, which Feishu requires before it lets you save a long-connection subscription, and it checks each step as you go.

## 1. Create the app

Open the [developer console](https://open.feishu.cn/app) → **Create Custom App**.

- Name: with the EVA persona, call it **MAGI**, since people will @ it by name. Otherwise anything works.
- Description and icon are up to you.

Inside the app, go to **Add Features** → add **Bot**.

## 2. Grant permissions

**Permissions & Scopes** → **Batch import/export**, paste the block below → **Next** → **Apply**. `init` prints the same block in step 1.

```json
{
  "scopes": {
    "tenant": [
      "im:message",
      "im:message:send_as_bot",
      "im:message:readonly",
      "im:message:update",
      "im:message.p2p_msg:readonly",
      "im:message.group_at_msg:readonly",
      "im:message.group_msg",
      "im:resource",
      "im:chat:readonly",
      "bitable:app"
    ],
    "user": []
  }
}
```

What each one is for:

| Scope | Used to |
|---|---|
| `im:message`, `im:message:send_as_bot` | Post feedback cards and fix reports, reply to DMs |
| `im:message:readonly` | Read replies under a card (like "no need to fix this") |
| `im:message:update` | Keep the progress line on each card current |
| `im:message.p2p_msg:readonly`, `im:message.group_at_msg:readonly` | Receive DMs and @-mentions in groups |
| `im:message.group_msg` | Read all group messages, to spot bugs someone reported that nobody picked up. **Sensitive; needs admin approval.** Without it you only lose that one feature |
| `im:resource` | Send and receive images in messages |
| `im:chat:readonly` | See which groups it is in and who is there (for @-mentions) |
| `bitable:app` | Read and write the Base, including screenshot attachments |

If the import says a scope does not exist (Feishu renames one now and then), delete that line and import again. `doctor` will name anything still missing and give you a one-click link to grant it.

## 3. Copy the App ID and App Secret

They are under **Credentials & Basic Info**. Paste them into `init`.

## 4. Subscribe to events (so it can hear you)

**`init` must be running for this step** (or MAGI itself). Otherwise Feishu says it can't detect a connection and won't save.

**Events & Callbacks**:

- **Event configuration**: choose **Receive events through persistent connection** → save → **Add events**, search for **Message received** (`im.message.receive_v1`).
- **Callback configuration**: also choose the persistent connection → save → **Add callback**, search for **Card action** (`card.action.trigger`). Buttons such as "Retry" on the cards rely on it.

With a persistent connection MAGI dials out to Feishu, so your server needs no public address and no open port.

## 5. Publish

**Version Management & Release** → **Create a version** → set availability to the people who will use it (the ops group, or everyone) → submit. It takes effect once a workspace admin approves it in Feishu.

**Every later change to permissions or events needs a new version before it takes effect.** This is the most common "I enabled it, why doesn't it work".

## 6. Add it to your ops group

In the group: **Settings** → **Bots** → **Add Bot** → pick MAGI. Step 3 of `init` lists the groups it's in for you to pick, so you never need to look up a chat ID.

## 7. Give it a Base

Create an empty Base (multidimensional table). **Not inside a Wiki**: Wiki-hosted Bases use different links that the bot can't open.

Top right **…** → **More** → **Add document app** → pick MAGI → give it **Can edit**.

Paste the link from the address bar into `init`; it creates the three tables. The layout is in [tables.md](tables.md).

## 8. A form for feedback

In the 用户反馈 (feedback) table, add a **Form view** showing only these five questions: 具体说说, 你遇到的是？, 截个图？, 在哪个页面？, 怎么联系你？. Put the form link behind your site's "Feedback" button or in your user group.

Within two minutes of a submission, MAGI posts a card in the ops group.

## Optional: the digest bot, EVA-02

If you have user chat groups (WeChat or otherwise) and want people to hand in screenshots and get a daily "what users are saying" report, create a second app with steps 1, 3, 4, 5 and 6 above, except:

- Name it **EVA-02** (EVA persona) or anything you like
- It only needs `im:message`, `im:message:send_as_bot`, `im:message.p2p_msg:readonly`, `im:message.group_at_msg:readonly`, `im:resource`
- Subscribe to **Message received** only; no callback

Then add a form to the 微信群截图 (screenshots) table and give its link to `init`. You can skip this app: MAGI will post the reports and reminders itself, you just can't chat with the digest bot.

## Troubleshooting

| What you see | Most likely |
|---|---|
| DMs to the bot get no reply | Events not subscribed, no new version published since, or MAGI isn't running. Run `doctor` |
| @-mentions in the group get no reply | The bot isn't in that group, or `im:message.group_at_msg:readonly` is missing |
| "Can't read this Base" | The app wasn't added to the Base (step 7), or the Base lives in a Wiki |
| An error containing an `open.feishu.cn/app/.../auth?q=...` link | A missing scope. Open the link, grant it, **then publish a new version** |
