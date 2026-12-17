# -*- coding: utf-8 -*-
"""Train a reinforcement learning temporal differential neural network
for one game.

Created on Fri Dec  4 07:08:37 2026
@author: annda
"""

# %%   imports

import argparse
import random
import sys
import time
import tqdm


import ai_player
import animator
import cfg_keys as ckey
import man_config
import man_path
import re_learn_td


# completely disable the animator
animator.ENABLED = False

# %%   trainer


def setup(cargs):
    """Get the command line argument and start training."""

    game_str = cargs.gamename
    if not game_str:
        raise NotImplementedError(f'Unknown game name: {game_str}')

    if man_config.VAR_SEP in game_str:
        man_config.read_params_data(need_descs=False)

        gamename, variant = man_config.game_name_to_parts(game_str)
        print(f'Training game {gamename}:{variant}')
    else:
        gamename = game_str
        variant = None
        print(f'Training game {gamename}')

    filename = man_path.find_gamefile(gamename)
    game, pdict = man_config.make_game(filename, variant)

    # TODO adjust any other player parameters for training
    pdict[ckey.ALGORITHM] = 're_learn_td'
    pdict[ckey.DIFFICULTY] = 3               # always train on max difficulty
    player = ai_player.AiPlayer(game, pdict)

    if cargs.restart:

        if cargs.features:
            player.algo.add_features(cargs.features)

        if cargs.nbr_hidden:
            player.algo.nnet.config_network(len(player.algo.game_feats()),
                                            cargs.nbr_hidden)

        print("Restarting with random weights")

    return game, player


def play_a_game(move_limit, game, player):
    """Play one game, leaving 'game' setup as the game
    ended.
    Return the game winner and the list of features."""

    game.new_game()
    game_turns = [player.algo.game_feats()]

    for _ in range(move_limit):

        move = player.pick_move()
        cond = game.move(move)
        game_turns += [player.algo.game_feats(cond)]

        if cond and cond.is_game_over():
            break

        if cond and cond.is_round_over():
            game.new_game(new_round=True)

        if game.info.mustpass:
            game.test_pass()

    else:
        # if moves maxed out, can't score the game
        return None

    return game_turns


def train_repeats(cargs, player, game_turns):
    """Train each game a number times."""

    end_reward = player.algo.reward()
    for _ in range(cargs.nbr_repeats):
        player.algo.nnet.train_one_episode(game_turns, end_reward)


def train_cycles(cargs):
    """Do a bunch of training cycles for each game played."""

    game, player = setup(cargs)
    player.algo.explore = True

    move_limit = 500
    if game.info.rounds:
        move_limit *= 4
    if game.info.repeat_turn:
        move_limit *= 2
    skipped = 0

    for cycle in tqdm.tqdm(range(cargs.nbr_runs)):

        game_turns = play_a_game(move_limit, game, player)

        if game_turns:
            train_repeats(cargs, player, game_turns)
        else:
            skipped += 1

        if cargs.save_interval and not (cycle + 1) % cargs.save_interval:
            player.algo.write_nnet(cycle + 1)

    if skipped:
        print(f'Too many moves in {skipped} games (no back prop).')
    player.algo.write_nnet()


def parse_command_line():
    """Parse the command and return the name space."""

    parser = argparse.ArgumentParser(
        description="Train a reinformence-learning, temporal-difference neural network.")

    parser.add_argument('gamename',
                        nargs=None,
                        default=None,
                        help='Game or filename.')

    parser.add_argument('--restart', action='store_true',
                        help="""Restart the training--do not load the previous nn.\n
                        Default: %(default)s""")

    parser.add_argument('--nbr_runs', action='store',
                        default=10, type=int,
                        help="""Select the number of training cycles.\n
                        Default: %(default)s""")

    parser.add_argument('--save_interval', action='store',
                        type=int,
                        help="""Save every interval training episodes.\n
                        0 for none.\n
                        Default: 1/10 of nbr_runs""")

    parser.add_argument('--nbr_hidden', action='store',
                        type=int,
                        help="""Select the number of hidden nodes.""")

    parser.add_argument('--nbr_repeats', action='store',
                        default=1, type=int,
                        help="""Select the number of time to train each game\n
                        Default: %(default)s""")

    parser.add_argument('--features', action='store',
                        type=str, nargs='+',
                        choices=list(re_learn_td.FEATURES.keys()),
                        help="""Define the extra features to include.""")

    try:
        cargs = parser.parse_args()
    except argparse.ArgumentError:
        parser.print_help()
        sys.exit()

    if cargs.save_interval is None:
        cargs.save_interval = int(cargs.nbr_runs / 10)

    if ((cargs.nbr_hidden and not cargs.restart) or
        (not cargs.nbr_hidden and cargs.restart)):
        print("--nbr_hidden and --restart must be used together")
        sys.exit()

    if (cargs.features and not cargs.restart):
        print("--features may only be used with --restart")
        sys.exit()

    print()
    for var, val in vars(cargs).items():
        print(var, val, sep=': ')
    print()

    return cargs


# %%    main

if __name__ == '__main__':

    random.seed(time.time())

    # TODO for debugging
    # sys.argv = ['train', 'Bakuk',
    #             '--nbr_runs', '10',
    #             # '--save_interval', '1',
    #             '--restart',
    #             '--nbr_hidden', '40',
    #             '--features', 'evens',
    #             ]

    cmd_line = parse_command_line()
    train_cycles(cmd_line)
