/** Public links may open the existing prayer form without requiring a login. */
export function initialScreen(search = ''): 'home' | 'oracao' {
  return new URLSearchParams(search).get('screen') === 'oracao' ? 'oracao' : 'home';
}

export function initialScreenFromLocation(): 'home' | 'oracao' {
  const location = (globalThis as { location?: { search?: string } }).location;
  return initialScreen(location?.search || '');
}
