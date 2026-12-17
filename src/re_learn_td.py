# -*- coding: utf-8 -*-
"""REinforcement LEARNing Temporal Difference player for
mancala.


ReLearnTD is the ai_player interface that uses a trained
ReTempDiffNNet.

Created on Sun Nov 29 14:49:23 2026
@author: annda"""



# %%  imports

import collections
import dataclasses as dc
import enum
import operator as op
import random

import numpy as np

import ai_interface
import rltd
import game_info as gi



# %% features

class Normal(enum.Enum):
    """Value to use for normalizing the scorer function return value."""

    SKIP = enum.auto()
    TOTAL_SEEDS = enum.auto()
    DBL_HOLES = enum.auto()


@dc.dataclass()
class Scorer():
    """Table entry for the scorers."""

    norm_factor: int
    func: collections.abc.Callable[[object, gi.WinCond], float]

FEATURES = {'rturn': Scorer(Normal.SKIP, 'score_repeat_turn'),
            'capts': Scorer(Normal.TOTAL_SEEDS, 'score_child_stores'),
            'child': Scorer(Normal.DBL_HOLES, 'score_children'),
            'evens': Scorer(Normal.TOTAL_SEEDS, 'score_diff_evens'),
            'seeds': Scorer(Normal.TOTAL_SEEDS, 'score_diff_seeds'),
            'empty': Scorer(Normal.DBL_HOLES, 'score_diff_empties'),
            'access': Scorer(Normal.DBL_HOLES, 'score_access'),
            }


# %% ReLearnTD


class ReLearnTD(ai_interface.AiAlgorithmIf):
    """A class to enable use a pretrained neural network to pick_moves."""

    # TODO consider breaking the trainer stuff into a separate class
    # that isn't built if we are not training

    def __init__(self, game, player):

        super().__init__(game, player)

        self.total_seeds = self.game.cts.total_seeds

        self.scorers = []
        self.snames = []
        self.last_scores = ''
        self.explore = False   # don't explore unless training

        self.nnparams = rltd.RLTDParams(learn_rates=[0.0100, 0.0071],  # alpha
                                        momentum=0.3,                  # eta
                                        hidden_xfer_name='mtanh',
                                        output_xfer_name='linear',
                                        nstate_discount=0.8,        # gamma
                                        time_discount=0.7,          # lambda
                                        explotation=0.6)          # epsilon

        filename = game.filename[:-4] if game.filename else 'rltd_data'

        self.nnet = rltd.ReTempDiffNNet(filename,
                                        rltd_params=self.nnparams)

        if self.nnet.config_file_avail(filename):
            feat_list = self.nnet.read_file()
            self.add_features(feat_list)


    def __str__(self):

        outstr = 'TempDiff('
        outstr += f'features={self.nnet.nbr_inputs}, {self.snames}, '
        outstr += f'hidden={self.nnet.nbr_hiddens})'

        return outstr


    def add_features(self, feat_list):
        """Add a list of the scorer features to the network inputs.

        Collect the functions from the player and determine the
        normalization factor to use for each."""

        self.scorers = []
        self.snames = feat_list

        for feature in feat_list:

            feat_info = FEATURES[feature]

            norm = 1.0
            if feat_info.norm_factor == Normal.TOTAL_SEEDS:
                norm = float(self.game.cts.total_seeds)
            elif feat_info.norm_factor == Normal.DBL_HOLES:
                norm = float(self.game.cts.dbl_holes)

            self.scorers += [(norm, getattr(self.player, feat_info.func))]


    def write_nnet(self, nbr=0):
        """Add the list of scorers being used."""

        self.nnet.write_file(nbr, ', '.join(self.snames))


    def game_feats(self, end_cond=None):
        """Return game features for a neural network.

        The current player's features are always listed first
        in each grouping.
        """

        game = self.game
        holes = game.cts.holes
        dholes = game.cts.dbl_holes

        features = [1, 0] if game.turn else [0, 1]

        # TODO change sign of non-turn player, dont change order???
        if game.turn:
            seeds = game.board[holes:dholes] + game.board[0:holes]
            seeds += game.store[::-1]
        else:
            seeds = game.board.copy()
            seeds += game.store
        seeds = [quot / game.cts.total_seeds for quot in seeds]
        features += seeds

        # TODO support games with move unlocks, blocks, chilren, owners
        # these are the features MCTS supports

        for norm, scorer in self.scorers:
            # scores are for max player, but the nnet should adjust the sign
            features += [scorer(end_cond) / norm]

        # 1.0 is for the input bias
        return np.array(features + [1.0])


    def reward(self):
        """Determine game outcome reward.
           -1  if current player lost
            0  if tie or when non-terminal game state
            1  if current player won
        """

        cond = self.game.mdata.win_cond if self.game.mdata else None

        if cond:
            if cond.is_tie():
                return 0

            if cond.is_win():

                # TODO when exactly should the reward be 1, which player?
                if self.game.mdata.winner == self.game.turn:
                    return 1

                return -1

        return 0


    def pick_move(self):
        """Pick a move for the game.

        If explore is True, then there is a (1 - self.nnet.explotation)%
        chance that a random move is picked."""

        moves = self.game.get_moves()
        assert moves, 'TempDiff called when no moves available.'

        best_moves = []
        last_scores = ''

        saved_state = self.game.state
        scores = []
        be_greedy = False
        for move in moves:
            with self.game.restore_state(saved_state):

                cond = self.game.move(move)

                # either player win
                be_greedy |= cond in [gi.WinCond.WIN, gi.WinCond.ROUND_WIN]

                score = self.nnet.predict(self.game_feats(cond))
                scores += [score]
                last_scores += f'm{move} {score}, '

        if (not be_greedy and self.explore and
            rltd.rand_norm() > self.nnparams.explotation):

            self.last_scores ='Random explore move'
            return random.choice(moves)

        max_player = self.player.is_max_player()
        comparer = op.gt if max_player else op.lt

        # TODO support easier difficulties by choosing from the better moves
        best_score = scores[0]
        best_moves = [moves[0]]
        for move, score in zip(moves[1:], scores[1:]):

            if comparer(score, best_score):  # TODO these are floats use a range?
                best_score = score
                best_moves = [move]
            elif score == best_score:
                best_moves += [move]

        # :-2 to remove final ', '
        self.last_scores = 'TempDiff ' + last_scores[:-2] + '.'
        return random.choice(best_moves)


    def get_move_desc(self):
        """Return a description of the last move."""
        return self.last_scores


    def set_params(self, *args):
        """Set the difficulty parameters."""

        raise NotImplementedError("set_params")
