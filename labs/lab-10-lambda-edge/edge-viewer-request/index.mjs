// Viewer-request: normalize the path before the cache lookup.
// This lab uses a header-presence gate, not cryptographic authentication.
const AUTH_HEADER = 'x-usms-student';
const PROTECTED_PREFIX = '/transcripts/';
export const handler = async (event) => {
  const request = event.Records[0].cf.request;
  request.uri = request.uri.toLowerCase();
  if (!request.uri.startsWith(PROTECTED_PREFIX)) return request;
  const studentHeader = request.headers[AUTH_HEADER];
  const studentId = studentHeader && studentHeader[0] && studentHeader[0].value;
  if (!studentId) return {
    status: '403', statusDescription: 'Forbidden',
    headers: {
      'content-type': [{key: 'Content-Type', value: 'application/json'}],
      'cache-control': [{key: 'Cache-Control', value: 'no-store'}],
      'x-usms-edge': [{key: 'X-USMS-Edge', value: 'viewer-request-deny'}]
    },
    body: JSON.stringify({message: 'transcript access requires an authenticated session'})
  };
  request.headers['x-usms-edge'] = [
    {key: 'X-USMS-Edge', value: `viewer-request-allow;student=${studentId.toLowerCase()}`}
  ];
  return request;
};
