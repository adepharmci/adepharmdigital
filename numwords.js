// Montant en lettres (français) : « 1 500 » -> « mille cinq cents »
const U = ['zéro', 'un', 'deux', 'trois', 'quatre', 'cinq', 'six', 'sept', 'huit', 'neuf', 'dix', 'onze', 'douze', 'treize', 'quatorze', 'quinze', 'seize', 'dix-sept', 'dix-huit', 'dix-neuf'];
const T = ['', '', 'vingt', 'trente', 'quarante', 'cinquante', 'soixante'];

function below100(n, final) {
  if (n < 20) return U[n];
  const d = Math.floor(n / 10), u = n % 10;
  if (d <= 6) return T[d] + (u === 0 ? '' : u === 1 ? ' et un' : '-' + U[u]);
  if (d === 7) return 'soixante' + (u === 1 ? ' et onze' : '-' + U[10 + u]);
  if (d === 8) return u === 0 ? 'quatre-vingt' + (final ? 's' : '') : 'quatre-vingt-' + U[u];
  return 'quatre-vingt-' + U[10 + u];
}

function below1000(n, final) {
  const c = Math.floor(n / 100), r = n % 100;
  if (c === 0) return below100(r, final);
  if (c === 1) return 'cent' + (r ? ' ' + below100(r, final) : '');
  return U[c] + ' cent' + (r === 0 ? (final ? 's' : '') : ' ' + below100(r, final));
}

export function enLettres(value) {
  const n = Math.floor(Math.abs(Number(value) || 0));
  if (n === 0) return 'zéro';
  if (n >= 1e12) return String(n);
  const milliard = Math.floor(n / 1e9), million = Math.floor((n % 1e9) / 1e6), mille = Math.floor((n % 1e6) / 1e3), reste = n % 1e3;
  const p = [];
  if (milliard) p.push(below1000(milliard, false) + ' milliard' + (milliard > 1 ? 's' : ''));
  if (million) p.push(below1000(million, false) + ' million' + (million > 1 ? 's' : ''));
  if (mille) p.push(mille === 1 ? 'mille' : below1000(mille, false) + ' mille');
  if (reste) p.push(below1000(reste, true));
  return p.join(' ');
}
