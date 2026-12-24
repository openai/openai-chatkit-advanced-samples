# Cat Lounge

Look after a virtual cat. Each conversation has its own cat, name and care history. The dashboard shows energy, happiness and cleanliness as you play.

## Quickstart

Follow the [setup instructions](../../README.md#quickstart), run `npm run cat-lounge` from the repository root and open [localhost:5170](http://localhost:5170).

## Try it

1. Ask “What should I name the cat?” Choose a suggestion or request another set. The first name you choose becomes permanent for that conversation.
2. Type `/care` and choose a care action. Watch the dashboard change. You can also ask “Feed the cat a tuna treat.”
3. Ask “Can I see the cat’s profile card?” Then try “How are you feeling?” to see the cat speak.
4. Ask for a picture of your cat. The image tool streams partial results as the picture takes shape.

## Follow the code

- The [name picker](backend/app/widgets/name_suggestions_widget.py) uses `cats.select_name` to save a choice on the server. The [React panel](frontend/src/components/ChatKitPanel.tsx) handles `cats.more_names` and the `/care` menu.
- The [server](backend/app/server.py) saves the name and conversation title before streaming the selected card. It passes the latest 20 thread items to the agent, including hidden updates such as `<CAT_NAME_SELECTED>` and `<FED_CAT>`.
- The [agent](backend/app/cat_agent.py) changes the cat’s stats and sends `update_cat_status` or `cat_say` effects. The [client store](frontend/src/store/useAppStore.ts) applies them to the active conversation.
- The [profile card](backend/app/widgets/profile_card_widget.py) displays the cat’s details. To adjust image streaming, keep the partial image counts in the agent and server in sync.
