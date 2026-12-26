let letter = null;
let favoriteId = null;

async function postJson(url, body) {
  return fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

async function fillLetter() {
  const responses = await Promise.all([
    fetch('/api/v1-letter'),
    fetch('/api/favorites'),
  ]);
  const [letterData, favoritesData] = await Promise.all(
    responses.map((response) => response.json()),
  );

  letter = letterData.letter;
  document.querySelector('.letter').innerText = letter;

  // Check if this letter is already favorited
  const favorite = favoritesData.favorites.find((fav) => fav.content === letter);
  if (favorite) {
    favoriteId = favorite.id;
    document.querySelector('.heart').classList.add('selected');
  }

  document.querySelector('.container').classList.add('visible');
}

async function toggleFavorite() {
  this.classList.toggle('selected');
  if (this.classList.contains('selected')) {
    const response = await postJson('/api/favorite', { letter });
    favoriteId = (await response.json()).id;
  } else {
    await postJson('/api/unfavorite', { id: favoriteId });
    favoriteId = null;
  }
}

document.querySelector('.heart').addEventListener('click', toggleFavorite);
fillLetter();
