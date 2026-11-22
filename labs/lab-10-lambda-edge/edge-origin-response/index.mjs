// Origin-response: attach headers before the response enters the edge cache.
const SECURITY_HEADERS = {
  'content-security-policy': {key: 'Content-Security-Policy', value: "default-src 'self'"},
  'strict-transport-security': {key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains'},
  'x-content-type-options': {key: 'X-Content-Type-Options', value: 'nosniff'},
  'x-frame-options': {key: 'X-Frame-Options', value: 'DENY'},
  'referrer-policy': {key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin'}
};
const TRANSCRIPT_CACHE_CONTROL = 'public, max-age=300, s-maxage=3600';
export const handler = async (event) => {
  const {request, response} = event.Records[0].cf;
  for (const [name, header] of Object.entries(SECURITY_HEADERS)) response.headers[name] = [header];
  if (request.uri.startsWith('/transcripts/')) {
    response.headers['cache-control'] = [{key: 'Cache-Control', value: TRANSCRIPT_CACHE_CONTROL}];
  }
  const upstream = request.headers['x-usms-edge'];
  response.headers['x-usms-edge-chain'] = [{
    key: 'X-USMS-Edge-Chain',
    value: upstream && upstream[0] ? `${upstream[0].value};origin-response` : 'origin-response-only'
  }];
  return response;
};
