// Test signer only, until pkg/s3. No caller-supplied URL, bucket or object name.
import { AwsClient } from 'aws4fetch';

export async function exercise(env, size, methods, payload) {
  const client = new AwsClient({ service: 's3', region: 'auto', retries: 0,
    accessKeyId: env.AWS_ACCESS_KEY_ID, secretAccessKey: env.AWS_SECRET_ACCESS_KEY });
  const url = `https://t3.storage.dev/rosfs-lab/cloud-test/${crypto.randomUUID()}`;
  const data = payload ?? new Uint8Array(size).fill(177);
  const timing = { size };
  async function request(method) {
    const start = Date.now();
    const response = await client.fetch(url, { method, redirect: 'manual', body: method === 'PUT' ? data : undefined });
    if (!response.ok) throw Error(`${method} ${response.status}`);
    const bytes = new Uint8Array(await response.arrayBuffer());
    timing[method] = Date.now() - start;
    if (method === 'GET' && (bytes.length !== size || bytes.some(b => b !== 177))) throw Error('wrong data');
    if (method === 'HEAD' && Number(response.headers.get('content-length')) !== size) throw Error('wrong size');
  }
  try {
    for (const method of methods) await request(method);
  } finally {
    await request('DELETE');
  }
  return timing;
}
