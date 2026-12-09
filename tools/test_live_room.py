"""Renderer spike: socket framing, object diffs, and terrain conversion."""
import unittest

from live_room import RoomState, inner_messages, terrain_tiles


class LiveRoomTests(unittest.TestCase):
    def test_sockjs_frames(self):
        self.assertEqual(inner_messages('o'), [])
        self.assertEqual(inner_messages('h'), [])
        self.assertEqual(inner_messages('a["auth ok abc"]'), ['auth ok abc'])

    def test_object_diffs_preserve_missing_fields_and_remove_null(self):
        room = RoomState()
        room.apply({'objects': {'a': {'type': 'creep', 'x': 3,
                                      'store': {'energy': 5, 'H': 2},
                                      'body': [1, 2]}}})
        frame = room.apply({'objects': {'a': {'x': 4, 'store': {'energy': 7},
                                              'body': [3]},
                                         'b': {'type': 'source'}}})
        objects = {o['_id']: o for o in frame['objects']}
        self.assertEqual(objects['a']['x'], 4)
        self.assertEqual(objects['a']['store'], {'energy': 7, 'H': 2})
        self.assertEqual(objects['a']['body'], [3])
        self.assertEqual(objects['a']['type'], 'creep')
        self.assertEqual(len(room.apply({'objects': {'a': None}})['objects']), 1)

    def test_terrain_tiles(self):
        tiles = terrain_tiles('0123' + '0' * 2496)
        self.assertEqual(tiles, [{'x': 1, 'y': 0, 'type': 'wall'},
                                 {'x': 2, 'y': 0, 'type': 'swamp'},
                                 {'x': 3, 'y': 0, 'type': 'wall'}])
        with self.assertRaises(ValueError):
            terrain_tiles('short')


if __name__ == '__main__':
    unittest.main()
