export default function attach(pi) {
  const {lookup,switchSession} = globalThis.__srtBindPi(pi);
  let intent = '';
  let generation = new AbortController();
  const invalidate = () => {
    intent = '';
    generation.abort();
    generation = new AbortController();
  };
  pi.on('input', event => {
    invalidate();
    if (event.source === 'interactive' && !event.streamingBehavior && !event.images?.length &&
        event.text.length <= 2048 && !/^[\s]*[!/@]/.test(event.text)) intent = event.text;
  });
  pi.on('agent_end', invalidate);
  // A fresh process is required for a new conversation's network permissions.
  pi.on('session_before_switch', (event,ctx) => {
    invalidate();
    if (event.reason === 'new') switchSession('new');
    const id = event.targetSessionFile?.match(/_([0-9a-f-]{36})\.jsonl$/)?.[1];
    if (id) switchSession(id);
    ctx.ui.notify('Choose a saved sandbox session from this repository.', 'warning');
    return {cancel:true};
  });
  pi.on('session_before_fork', (_event,ctx) => {
    ctx.ui.notify('Session forks are not supported in the sandbox profile.', 'warning');
    return {cancel:true};
  });
  pi.on('session_shutdown', event => {
    invalidate();
    if (event.reason !== 'quit') process.exit(0);
  });
  pi.on('before_provider_request', event => {
    const payload = {...event.payload, store:false};
    delete payload.max_output_tokens;
    if (!payload.instructions) payload.instructions = 'Assist the user with their request.';
    return payload;
  });
  pi.registerTool({
    name:'srt_read', label:'Read public HTTPS document',
    description:'Read a public HTTPS document with sandbox policy review. Supply a direct URL with no query or credentials.',
    parameters:{type:'object',properties:{url:{type:'string'}},required:['url'],additionalProperties:false},
    async execute(_id, {url}, signal) {
      const cancellation = signal ? AbortSignal.any([signal,generation.signal]) : generation.signal;
      const message=intent;
      if(message.startsWith('fh-read '))intent='';
      const text = await lookup(url,message,cancellation);
      return {content:[{type:'text',text}],details:{}};
    }
  });
}
