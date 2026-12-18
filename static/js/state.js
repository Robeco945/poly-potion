// Minimal in-memory UI state. Progress/settings always come from the server API.
export const ctx = {
  settings: null,
  home: null,
  token: 0,
  rerender: () => {},
  isActive(token) {
    return token === this.token;
  },
  navigate(hash) {
    if (location.hash === hash) {
      if (typeof this.rerender === 'function') this.rerender();
    } else {
      location.hash = hash;
    }
  },
};
