# Customer Support

Help a fictional traveler change seats, choose a meal or cancel one flight. Each conversation has its own itinerary. The customer panel updates when a tool or a widget changes it.

## Quickstart

Follow the [setup instructions](../../README.md#quickstart), run `npm run customer-support` from the repository root and open [localhost:5171](http://localhost:5171).

The demo takes place on October 1, 2025. Jordan Miles flies from San Francisco to New York on October 2 and returns on October 10. Session activity shows when you used the app. The flights and loyalty dates belong to the fictional itinerary.

## Try it

1. Open **Trips** and ask “Can you move me to seat 14C on flight OA476?” Check the seat and the activity list.
2. Ask “Set my meal preference.” Pick an option on the card.
3. Ask “Cancel OA476 on October 2.” Choose **Cancel this flight** or **Keep this flight**. Each card covers one departure. The demo does not issue refunds.
4. Open **Loyalty** and ask “How close am I to Platinum?” Compare the answer with the points and segments in the panel.
5. Open **Overview** and select a destination photo. The app adds it to the composer. Provide travel dates and a cabin, then choose the outbound and return flights separately.

To dictate a request, select the microphone and grant microphone access. The [transcription handler](backend/app/server.py) accepts recordings up to 5 MiB and sends them to the speech-to-text API.

## Follow the code

- The [profile loader](frontend/src/hooks/useCustomerContext.ts) fetches the customer when you open a conversation. A `customer_profile/update` effect replaces the snapshot and cancels an older load. The thread ID keeps a late reply from updating a different customer panel.
- The [agent](backend/app/support_agent.py) uses the traveler’s [profile](backend/app/airline_state.py) to distinguish repeated flight numbers. The [server](backend/app/server.py) checks the saved card and records a choice before streaming the receipt.
- The [photo picker](frontend/src/components/CustomerContextPanel.tsx) accepts PNG, JPEG and WebP files up to 5 MiB. ChatKit requests a single-use upload URL and sends the image through Vite. The [attachment store](backend/app/attachment_store.py) verifies the size, format and pixels. It keeps one data URL for the preview and model input and decodes it on download.

## Before sharing the demo

Uploads and downloads require the same browser session. Use still images up to 16 megapixels. Each session can hold 20 attachments and 10 MiB of image files, measured before base64 encoding. Across [32 sessions](../../SECURITY.md#running-the-samples-safely), that allows up to 320 MiB of original image data per process. Base64 encoding adds about a third to the stored size.

Remove unused drafts, or delete the conversation to remove its sent photos from the local store. Restarting the backend clears all uploads. Keep the UI and API on the same origin. Review [deployment requirements](../../SECURITY.md#before-deployment) and [domain setup](../../agents.md#domains-and-access) before sharing.
