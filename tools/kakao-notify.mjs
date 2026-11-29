import { createCipheriv, createDecipheriv, createHash, randomBytes } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { appendFileSync, readFileSync, unlinkSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const blog = 'https://katescontents2026-maker.github.io/daily-30-minute-reading/';
const temporary = process.env.RUNNER_TEMP;
const pendingMessage = join(temporary, 'kakao-pending-message.json');
const sealedState = join(temporary, 'kakao-refresh-state.json');

async function jsonRequest(url, label, options = {}) {
  const response = await fetch(url, { ...options, signal: AbortSignal.timeout(20000) });
  if (!response.ok) throw new Error(`${label}: HTTP ${response.status}`);
  return response.json();
}

function protect(token, key) {
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', key, iv);
  const encrypted = Buffer.concat([cipher.update(token, 'utf8'), cipher.final()]);
  return JSON.stringify([iv, cipher.getAuthTag(), encrypted].map((part) => part.toString('base64')));
}

function recover(state, key) {
  const [iv, tag, encrypted] = JSON.parse(state).map((part) => Buffer.from(part, 'base64'));
  const decipher = createDecipheriv('aes-256-gcm', key, iv);
  decipher.setAuthTag(tag);
  return Buffer.concat([decipher.update(encrypted), decipher.final()]).toString('utf8');
}

async function readRefreshToken(artifactName, key, initialToken) {
  const headers = {
    Authorization: `Bearer ${process.env.GH_TOKEN}`,
    Accept: 'application/vnd.github+json',
  };
  const repository = `${process.env.GITHUB_API_URL}/repos/${process.env.GITHUB_REPOSITORY}`;
  const { artifacts } = await jsonRequest(
    `${repository}/actions/artifacts?name=${artifactName}`, 'List encrypted Kakao state', { headers },
  );
  const latest = artifacts.filter((item) => !item.expired)
    .sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id)[0];
  if (!latest) return initialToken;
  const archive = await fetch(`${repository}/actions/artifacts/${latest.id}/zip`, {
    headers, signal: AbortSignal.timeout(20000),
  });
  if (!archive.ok) throw new Error(`Download encrypted Kakao state: HTTP ${archive.status}`);
  const result = spawnSync('python3', ['-c', [
    'import io, sys, zipfile',
    'with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as archive:',
    '    entry = archive.getinfo("kakao-refresh-state.json")',
    '    assert entry.file_size < 4096',
    '    sys.stdout.buffer.write(archive.read(entry))',
  ].join('\n')], { input: Buffer.from(await archive.arrayBuffer()) });
  if (result.status !== 0) throw new Error('The encrypted Kakao state archive could not be read');
  return recover(result.stdout.toString('utf8'), key);
}

async function prepare() {
  const day = process.env.ISSUE_DATE;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day ?? '')) throw new Error('Invalid issue date');
  const issue = new URL(`${day}/`, blog);
  const published = await fetch(issue, { signal: AbortSignal.timeout(20000) });
  if (!published.ok) throw new Error(`The public reading is not available: HTTP ${published.status}`);
  const contents = await published.text();
  if (!contents.includes('class="reading"')) throw new Error('The public page does not contain the reading');

  const config = JSON.parse(process.env.KAKAO_TALK_CONFIG);
  const key = Buffer.from(config.state_key, 'hex');
  if (key.length !== 32 || !config.refresh_token || !config.client_id || !config.client_secret) {
    throw new Error('The Kakao connection is incomplete');
  }
  const fingerprint = createHash('sha256').update(key).digest('hex').slice(0, 16);
  const artifactName = `kakao-refresh-${fingerprint}`;
  const refreshToken = await readRefreshToken(artifactName, key, config.refresh_token);
  const authorization = await jsonRequest('https://kauth.kakao.com/oauth/token', 'Kakao sign-in refresh', {
    method: 'POST',
    redirect: 'error',
    body: new URLSearchParams({
      grant_type: 'refresh_token',
      client_id: config.client_id,
      client_secret: config.client_secret,
      refresh_token: refreshToken,
    }),
  });
  if (!authorization.access_token) throw new Error('Kakao did not issue a message access token');
  writeFileSync(sealedState, protect(authorization.refresh_token || refreshToken, key), { mode: 0o600 });
  writeFileSync(pendingMessage, JSON.stringify({
    accessToken: authorization.access_token, url: issue.href, day,
  }), { mode: 0o600 });
  appendFileSync(process.env.GITHUB_OUTPUT, `artifact_name=${artifactName}\n`);
}

async function send() {
  const { accessToken, url, day } = JSON.parse(readFileSync(pendingMessage, 'utf8'));
  try {
    const result = await jsonRequest('https://kapi.kakao.com/v2/api/talk/memo/default/send', 'KakaoTalk message', {
      method: 'POST',
      redirect: 'error',
      headers: { Authorization: `Bearer ${accessToken}` },
      body: new URLSearchParams({
        template_object: JSON.stringify({
          object_type: 'text',
          text: `아침 30분 독서 · ${day}\n오늘의 다섯 이야기를 열어 보세요.`,
          link: { web_url: url, mobile_web_url: url },
          button_title: '오늘 글 읽기',
        }),
      }),
    });
    if (result.result_code !== 0) throw new Error('KakaoTalk did not confirm delivery');
    console.log(`KakaoTalk confirmed the issue link for ${day}.`);
  } finally {
    unlinkSync(pendingMessage);
  }
}

try {
  if (process.argv[2] === 'prepare') await prepare();
  else if (process.argv[2] === 'send') await send();
  else throw new Error('Expected the prepare or send step');
} catch (error) {
  if (error instanceof SyntaxError) console.error('The notification configuration or API response was invalid');
  else console.error(error.message);
  process.exitCode = 1;
}
