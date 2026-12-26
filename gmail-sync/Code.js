// Sends new love letters from Gmail to the site. See README.md for setup.

const INGEST_URL = 'https://endless-love-letters.com/api/ingest';
const QUERY = 'from:me subject:"daily love letter"';
const FIRST_SYNC_FROM = '2026-03-25'; // Just before the last Takeout export
const OVERLAP_SECONDS = 2 * 24 * 60 * 60;
const BATCH_SIZE = 20;
// Gmail allows about 100 full emails a minute; this keeps it under 80.
const BATCH_PAUSE_MS = 15 * 1000;

// Run this once by hand. It schedules the daily sync and does the first one.
function install() {
  ScriptApp.getProjectTriggers()
    .filter((trigger) => trigger.getHandlerFunction() === 'sync')
    .forEach((trigger) => ScriptApp.deleteTrigger(trigger));
  ScriptApp.newTrigger('sync').timeBased().everyDays(1).atHour(5).create();
  sync();
}

function sync() {
  const props = PropertiesService.getScriptProperties();
  const token = props.getProperty('INGEST_TOKEN');
  if (!token) throw new Error('Set INGEST_TOKEN in Project Settings > Script Properties');

  // The site ignores letters it already has, so overlapping is harmless.
  const syncedTo = props.getProperty('SYNCED_TO');
  const since = syncedTo
    ? Number(syncedTo) - OVERLAP_SECONDS
    : Math.floor(new Date(FIRST_SYNC_FROM).getTime() / 1000);

  const ids = listMessageIds(`${QUERY} after:${since}`);
  let added = 0;
  for (let i = 0; i < ids.length; i += BATCH_SIZE) {
    if (i > 0) Utilities.sleep(BATCH_PAUSE_MS);
    const messages = ids
      .slice(i, i + BATCH_SIZE)
      .map((id) => Gmail.Users.Messages.get('me', id, { format: 'raw' }));
    added += send(messages, token);

    // Saved after every batch, so an interrupted run picks up where it stopped.
    const newest = Math.max(...messages.map((message) => Number(message.internalDate)));
    props.setProperty('SYNCED_TO', String(Math.floor(newest / 1000)));
  }
  console.log(`Checked ${ids.length} emails, added ${added} letters`);
}

// Oldest first
function listMessageIds(q) {
  const ids = [];
  let pageToken;
  do {
    const page = Gmail.Users.Messages.list('me', { q, pageToken, maxResults: 500 });
    (page.messages || []).forEach((message) => ids.push(message.id));
    pageToken = page.nextPageToken;
  } while (pageToken);
  return ids.reverse();
}

// Throws on any non-2xx response, which makes Google email you about the failure.
function send(messages, token) {
  const response = UrlFetchApp.fetch(INGEST_URL, {
    method: 'post',
    contentType: 'application/json',
    headers: { Authorization: `Bearer ${token}` },
    payload: JSON.stringify({
      messages: messages.map((message) => Utilities.base64Encode(message.raw)),
    }),
  });
  return JSON.parse(response.getContentText()).added;
}
