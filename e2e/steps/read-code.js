// The newest sign-in code sent to EMAIL, from Mailpit, the local stack's inbox. The app asks for the
// code only once the email is sent, so it is there. Maestro runs this on the computer, not the phone.
const INBOX = 'http://127.0.0.1:54324/api/v1';

const search = `query=${encodeURIComponent(`to:"${EMAIL}"`)}&limit=1`;
const newest = json(http.get(`${INBOX}/search?${search}`).body).messages[0];
const mail = json(http.get(`${INBOX}/message/${newest.ID}`).body);
output.code = /\b\d{6}\b/.exec(mail.Text)[0];
