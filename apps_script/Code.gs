/**
 * Emails the daily briefing to you at 7:30 AM India time, for free, from your own Gmail.
 * Setup: paste this into a new project at script.google.com, choose "setup" and click Run once.
 * If the prepared briefing isn't there by 7:40, it sends plain headlines instead.
 */
var BRIEFING_URL = 'https://raw.githubusercontent.com/SrikarBalusani/daily-news-briefing/main/briefings/latest.json';
var ZONE = 'Asia/Kolkata';
var SEND_FROM = 730;      // 7:30 AM
var FALLBACK_FROM = 740;  // 7:40 AM
var GIVE_UP_AT = 1200;    // noon
var BACKUP_FEEDS = [
  ['BBC Science', 'https://feeds.bbci.co.uk/news/science_and_environment/rss.xml'],
  ['The Guardian Science', 'https://www.theguardian.com/science/rss'],
  ['BBC World', 'https://feeds.bbci.co.uk/news/world/rss.xml'],
  ['The Hindu', 'https://www.thehindu.com/sci-tech/science/feeder/default.rss'],
  ['Ars Technica', 'https://feeds.arstechnica.com/arstechnica/index'],
  ['Smithsonian', 'https://www.smithsonianmag.com/rss/latest_articles/']
];

/** Run this once. It checks every 5 minutes from now on and sends you one test email. */
function setup() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'sendDailyBriefing') ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('sendDailyBriefing').timeBased().everyMinutes(5).create();
  sendTestNow();
}

function sendDailyBriefing() {
  var now = new Date();
  var today = Utilities.formatDate(now, ZONE, 'yyyy-MM-dd');
  var clock = Number(Utilities.formatDate(now, ZONE, 'HHmm'));
  if (clock < SEND_FROM || clock >= GIVE_UP_AT) return;
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return;
  try {
    var saved = PropertiesService.getScriptProperties();
    if (saved.getProperty('lastSent') === today) return;
    var briefing = fetchBriefing_();
    if (!briefing || briefing.date !== today) {
      if (clock < FALLBACK_FROM) return;  // try again in 5 minutes
      briefing = backupBriefing_(now);
    }
    send_(briefing);
    saved.setProperty('lastSent', today);  // only after a successful send, so failures are retried
  } finally {
    lock.releaseLock();
  }
}

function sendTestNow() {
  var briefing = fetchBriefing_() || backupBriefing_(new Date());
  briefing.subject = '[Test] ' + briefing.subject;
  send_(briefing);
}

function send_(briefing) {
  MailApp.sendEmail({
    to: Session.getEffectiveUser().getEmail(),
    name: 'Morning Briefing',
    subject: briefing.subject,
    body: briefing.text,
    htmlBody: briefing.html
  });
}

function fetchBriefing_() {
  try {
    var response = UrlFetchApp.fetch(BRIEFING_URL + '?t=' + Date.now(), { muteHttpExceptions: true });
    if (response.getResponseCode() !== 200) return null;
    var briefing = JSON.parse(response.getContentText());
    return briefing.subject && briefing.text && briefing.html ? briefing : null;
  } catch (e) {
    console.warn('Could not read the briefing: ' + e);
    return null;
  }
}

/** Used only if GitHub is late or down: up to two of yesterday's headlines from each backup feed. */
function backupBriefing_(now) {
  var yesterday = Utilities.formatDate(new Date(now.getTime() - 86400000), ZONE, 'yyyy-MM-dd');
  var stories = [];
  BACKUP_FEEDS.forEach(function (feed) {
    try {
      var response = UrlFetchApp.fetch(feed[1], { muteHttpExceptions: true });
      if (response.getResponseCode() !== 200) return;
      stories = stories.concat(readFeed_(response.getContentText(), feed[0], yesterday).slice(0, 2));
    } catch (e) {
      console.warn(feed[0] + ': ' + e);
    }
  });
  if (!stories.length) throw new Error('No backup headlines available yet; will retry in 5 minutes.');
  var note = "Today's full briefing wasn't ready, so here are yesterday's headlines.";
  return {
    subject: 'Morning headlines: ' + stories[0].title,
    text: note + '\n\n' + stories.map(function (s) {
      return s.title + '\n' + s.source + '\n' + s.link;
    }).join('\n\n'),
    html: '<div style="max-width:600px;font-family:Georgia,serif;font-size:16px;line-height:1.5"><p>' + note + '</p>' +
      stories.map(function (s) {
        return '<p><a href="' + escape_(s.link) + '">' + escape_(s.title) + '</a><br>' + escape_(s.source) + '</p>';
      }).join('') + '</div>'
  };
}

function readFeed_(xml, source, day) {
  return (xml.match(/<item[\s>][\s\S]*?<\/item>/g) || []).map(function (item) {
    return { title: field_(item, 'title'), link: field_(item, 'link'), when: new Date(field_(item, 'pubDate')), source: source };
  }).filter(function (s) {
    return s.title && /^https?:\/\//.test(s.link) && !isNaN(s.when) &&
      Utilities.formatDate(s.when, ZONE, 'yyyy-MM-dd') === day;
  });
}

function field_(item, name) {
  var found = item.match(new RegExp('<' + name + '[^>]*>([\\s\\S]*?)</' + name + '>'));
  if (!found) return '';
  return found[1].replace(/<!\[CDATA\[|\]\]>/g, '').replace(/<[^>]*>/g, '')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#0?39;|&apos;|&#8217;/g, "'")
    .replace(/&amp;/g, '&').trim();
}

function escape_(text) {
  return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
