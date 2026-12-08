#!/usr/bin/node
// FreeHand is always the unmodified console entry. Pi keeps its separate adapter.
const args = process.argv.slice(2);
const command = args[0];
try {
  if (command === 'pi' || ['pending', 'allow', 'deny', 'stats'].includes(command)) {
    await import('./integrated.mjs');
  } else if (command === 'freehand') {
    const {freehandTarget} = await import('./home-resume.mjs');
    const {cwd, sessionCwd, argv: rest} = await freehandTarget(args.slice(1));
    if (rest[0] === '--review' || rest[0] === '--integrated') {
      throw Error('Rail runs stock FreeHand with sandboxing, without auto-review or adapters.');
    }
    process.chdir(cwd);
    const {launchSandbox} = await import('./sandbox.mjs');
    process.exitCode = await launchSandbox(rest, {sessionCwd});
  } else if (command === 'github') {
    const {showGitHub} = await import('./github-read.mjs');
    process.exitCode = showGitHub(args.slice(1));
  } else if (command === 'review') {
    if (args.length !== 1) throw Error('Usage: rail review');
    const {showReview} = await import('./git-review.mjs');
    process.exitCode = showReview();
  } else if (command === undefined || command === '-h' || command === '--help') {
    console.log('Rail: sandboxed FreeHand and Pi\n\n  rail freehand [arguments]   Run stock FreeHand inside SRT (pick a session from HOME)\n  rail freehand -C <repo>    Choose a workspace explicitly\n  rail freehand doctor       Check the sandbox before using it\n  rail review                Inspect Git changes from your regular terminal\n  rail github <issue|pr> <owner/repo> <number>   Read a GitHub item\n  rail pi [arguments]        Run Pi with its existing integration');
  } else {
    throw Error('Unknown Rail command. Run rail --help.');
  }
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
