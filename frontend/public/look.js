// Runs before the first paint, so the page never flashes the wrong color. The rest is in src/look.ts.
try {
  document.documentElement.dataset.look = localStorage.getItem('unshaken-look') || 'device'
} catch {
  // Private windows can refuse. Then the device decides.
}
