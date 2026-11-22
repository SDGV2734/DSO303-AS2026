// Assessment A: a header applied at the viewer-response trigger.
export const handler = async (event) => {
  const response = event.Records[0].cf.response;
  response.headers['x-usms-served-by'] = [{key: 'X-USMS-Served-By', value: 'usms-edge'}];
  return response;
};
