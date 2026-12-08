// Preserve report links shared before campaigns had individual pages.
if (location.hash) {
  const campaign = location.hash === '#api-label' || location.hash === '#api-progress' ? 'automation-api' : 'mochi';
  location.replace('/campaigns/' + campaign + '/' + location.hash);
}
