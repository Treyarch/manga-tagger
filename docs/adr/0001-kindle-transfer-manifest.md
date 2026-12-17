# Keep the transfer manifest on the Kindle

The local library index uses file paths, which can change during a rename and have no meaning on another computer. Keep book identifiers, filenames and fingerprints in a transfer manifest alongside the managed collection so Manga Tagger can recognize its copies after a reinstall or on another computer. This adds a device write to each change, but a directory or filename alone cannot establish that Manga Tagger may remove a book.
