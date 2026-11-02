let opsPollBusy = false;
async function pollOpsStatus() {
  if (opsPollBusy) return;
  opsPollBusy = true;
  try {
    // A task-list failure must not prevent the independent device status read.
    await run(pollJob);
    await run(refreshRecovery);
  } finally { opsPollBusy = false; }
}
setInterval(pollOpsStatus,2500);
