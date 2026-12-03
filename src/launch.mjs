#!/usr/bin/node
// FreeHand is always the unmodified console entry. Pi keeps its separate adapter.
const args = process.argv.slice(2);
try {
  if (args[0] === 'pi' || ['pending','allow','deny','stats'].includes(args[0])) {
    await import('./integrated.mjs');
  } else {
    // Already-open shells may still supply the previous default reviewer option.
    if (args[0] === '--review') {
      args.splice(0, 2);
      console.error('FreeHand auto-review is paused; using sandbox only.');
    }
    if (args[0] === '--integrated') throw Error('FreeHand runtime adapters are disabled. Use srt freehand.');
    const {launchSandbox} = await import('./sandbox.mjs');
    process.exitCode = await launchSandbox(args);
  }
} catch (error) { console.error(error.message); process.exitCode = 1; }
