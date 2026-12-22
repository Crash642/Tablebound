import { refreshMenuData } from '../app/menu/menuData';
import { navigate } from '../app/router';

/**
 * The server has closed the game: back to the book. The book keeps the last list it read, so it learns of this save
 * first — «Continue» pressed at once used to open the previous party. An unanswered request does not keep the player.
 */
export async function toMenu(limit = 2000): Promise<void> {
  leaving = true;
  try {
    await Promise.race([refreshMenuData(), new Promise((r) => window.setTimeout(r, limit))]);
  } finally {
    leaving = false;
    navigate('/');
  }
}

let leaving = false;
/** This window closed the game itself and only waits for the book: nobody else did, there is nothing to announce. */
export const isLeaving = (): boolean => leaving;
