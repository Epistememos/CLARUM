export default function(component) {
  const { name, value } = component.data;  // an empty value signs this browser out
  document.cookie = `${name}=${value}; path=/; SameSite=Lax; max-age=${value ? 60 * 60 * 24 * 30 : 0}`;
}
