/** B5: what the two layers of one screen say to each other: the map does not work under a picture that closes it, and tells
 * the story itself (in small) where there is no picture over it. */
export interface Link { over: boolean; solid: boolean; /** B5.4: how much of the dark is still over the map as it opens: 1 = it is not to be seen yet */ dark?: number }
