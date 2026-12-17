# -*- coding: utf-8 -*-
"""REinforcement LEARNing Temporal Difference

Created on Sun Nov 29 14:49:23 2026
@author: annda"""



# %%  imports

import collections
import dataclasses as dc
import os
import os.path
import random

import numpy as np


# %% constants

# using actual max/min causes overflow and nan's in the math
MAX_FLT = 10000.0
MIN_FLT = -10000.0

END_CHARS = '\n\r, '

# number of training cycles written to the output file
TRAIN_CYCLES = 'train_cycles'


# %% parsers

def parse_ints(text):
    """Convert a comma separated line of text into a
    list of integers."""

    return [int(x.strip()) for x in text.strip(END_CHARS).split(',')]


def parse_floats(text):
    """Convert a comma separated line of text into a list of floats."""

    return [float(x.strip()) for x in text.strip(END_CHARS).split(',')]


def parse_strings(text):
    """Convert a comma separated line of text into substrings."""

    text = text.strip(END_CHARS)
    if not text:
        return []

    return [x.strip() for x in text.split(',')]



# %% xfer info

# these must be written so that they can be performed on an numpy ndarray


def rand_norm():
    """Return values from normal distribution with mean 0 and std 1"""

    return random.normalvariate()


def rand_weight():
    """Return a random value for a nn weight"""

    return random.uniform(-0.4, 0.4)


def sigmoid(z):
    """Apply the sigmoid function to z. Range [0, 1]."""

    return 1.0 / (1.0 + np.exp(-z))


def sigmoid_deriv(z):
    """Return the derivative of the sigmoid transfer function."""

    s = sigmoid(z)
    return s * (1 - s)


def tanh(z):
    """Apply the hyperbolic tangent.  Range [-1, 1]."""

    return np.tanh(z)


def tanh_deriv(z):
    """Return the derivative of the tanh transfer function."""

    return 1 - np.tanh(z) ** 2


MTANH_SCALE = 1.7159

def mtanh(z):
    """Modified tanh as suggested by Yann LeCun.
    f(+-1) approximately equals +-1."""

    return MTANH_SCALE * tanh(0.6666666666666667 * z)


def mtanh_deriv(z):
    """Derivative of modified tanh
       = (17159 / 15000) * (1 - tanh (2/3 * z) ** 2)"""

    return 1.1439333333333332 * (1 - np.tanh(0.6666666666666667 * z) ** 2)


def linear(z):
    """Ruturn the input parameter--a linear transfer function."""

    return z


def linear_deriv(_):
    """The derivative of the linear transfer function--slope of 1."""

    return 1


@dc.dataclass()
class Xfer():
    """Table entry for the transfer functions."""

    xfer: collections.abc.Callable[[float], float]
    xfer_prime: collections.abc.Callable[[float], float]
    min_val: float
    max_val: float


XFER_DICT = {'sigmoid' : Xfer(sigmoid, sigmoid_deriv, 0.0, 1.0),
             'tanh' : Xfer(tanh, tanh_deriv, -1.0, 1.0),
             'mtanh': Xfer(mtanh, mtanh_deriv, -MTANH_SCALE, MTANH_SCALE),
             'linear' : Xfer(linear, linear_deriv, MIN_FLT, MAX_FLT),
             }



# %%  RLTDParams


@dc.dataclass()
class RLTDParams:
    """A class for the parameters of the RLTD NNet.

    Defaults are intentionally not provided.
    The trainer sets them when creating the player.
    They are not needed when the game is being played."""

    ## Training parameters:
    # NN model params
    learn_rates: list[float]        # alpha

    momentum: float                   # eta
    hidden_xfer_name: str
    output_xfer_name: str

    # TD model params
    nstate_discount: float        # gamma
    time_discount: float          # lambda
    explotation: float               # epsilon



# %%

class ReTempDiffNNet:
    """REinforcement learning via TEMPoral DIFFerence with
    a Neural NETwork estimator."""

    def __init__(self, basepath,
                 nbr_inputs=10, nbr_hiddens=40, rltd_params=None):

        self.basepath = basepath
        self.nbr_inputs = nbr_inputs
        self.nbr_hiddens = nbr_hiddens
        self.prm = rltd_params

        # network weights
        self.input_weights = None
        self.hidden_weights = None

        # Working Variables
        self.h_ifld = None
        self.h_nout = None
        self.o_ifld = None
        self.o_nout = None
        self.ih_deltaw = None
        self.ho_deltaw = None
        self.gih = None
        self.gho = None
        self.train_cycles = 0

        self.create_arrays(init_weights=True)

        self.hidden_xfer = XFER_DICT[self.prm.hidden_xfer_name]
        self.output_xfer = XFER_DICT[self.prm.output_xfer_name]


    def config_network(self, nbr_inputs, nbr_hidden):
        """Change the size of the network and recreate the arrays."""

        self.nbr_inputs = nbr_inputs
        self.nbr_hiddens = nbr_hidden

        self.create_arrays(init_weights=True)


    def create_arrays(self, init_weights):
        """Create the arrays.

        The input bias is added in feature_tuple and is counted in
        the nbr_inputs.

        The hidden bias is not included in nbr_hiddens.
        Therefore, the weights, delta weights, hidden node outputs
        and summation gho sizes are increased by 1."""

        if init_weights:
            self.input_weights = np.array(
                [[rand_weight()
                  for _1 in range(self.nbr_hiddens)]
                 for _2 in range(self.nbr_inputs)])

            self.hidden_weights = np.array(
                [rand_weight()
                 for _ in range(self.nbr_hiddens + 1)])  # extra for bias

            self.train_cycles = 0

        ## Training Variables:
        #  induced field values for each node during a feed forward
        self.h_ifld = np.zeros(self.nbr_hiddens)
        self.o_ifld = 0.0

        #  node outputs for each node after a feed forward
        #    i.e. the transfer function is applied to induced field value
        self.h_nout = np.zeros(self.nbr_hiddens + 1)
        self.h_nout[self.nbr_hiddens] = 1.0
        self.o_nout = 0.0

        self.ih_deltaw = np.zeros([self.nbr_inputs, self.nbr_hiddens])
        self.ho_deltaw = np.zeros(self.nbr_hiddens + 1)

		# summation terms for  gih: input to hidden  gho: hidden to output
        # init_episode initializes, td_back_prop updates for episode states
        self.gih = np.zeros([self.nbr_inputs, self.nbr_hiddens])
        self.gho = np.zeros(self.nbr_hiddens + 1)


    def feed_forward(self, features):
        """Compute the prediction keeping intermediate computations
        for each node."""

        self.h_ifld = np.matmul(features, self.input_weights)
        # use slice to not assign the bias node
        self.h_nout[:self.nbr_hiddens] = self.hidden_xfer.xfer(self.h_ifld)

        self.o_ifld = np.matmul(self.h_nout, self.hidden_weights)
        self.o_nout = self.output_xfer.xfer(self.o_ifld)


    def predict(self, features):
        """Apply the neural network weights to the input features."""

        self.feed_forward(features)
        return self.o_nout


    def init_episode(self):
        """Initialize the summation terms for a new episode."""

        self.train_cycles += 1

        self.gho.fill(0.0)
        self.gih.fill(0.0)


    def td_back_prop(self, features_t, score_tp1, reward_tp1):
        """Do the temporal difference back propagation."""

        # compute current score and fill intermediate feed forward values
        score_t = self.predict(features_t)
        tdiff = (reward_tp1
                 + self.prm.nstate_discount * score_tp1
                 - score_t)

        # compute hidden/output layer weight deltas
        gradient = self.output_xfer.xfer_prime(self.o_ifld)

        self.gho = gradient * self.h_nout + self.prm.time_discount * self.gho
        self.ho_deltaw = (self.prm.momentum * self.ho_deltaw
                          + self.prm.learn_rates[1] * tdiff * self.gho)

        # compute input/hidden layer weight deltas
        ihgradients = self.hidden_xfer.xfer_prime(self.h_ifld)

		# slice because hidden_weights includes the hidden bias weight
        gvector = (gradient
                   * self.hidden_weights[:self.nbr_hiddens] * ihgradients)
        self.gih = (np.outer(features_t, gvector)
                    + self.prm.time_discount * self.gih)
        self.ih_deltaw = (self.prm.momentum * self.ih_deltaw
                          + self.prm.learn_rates[0] * tdiff * self.gih)

        # apply weight deltas
        self.hidden_weights += self.ho_deltaw
        self.input_weights += self.ih_deltaw


    def train_one_episode(self, feats_list, reward):
        """A game is an 'episode', do the temporal difference back
        propagation for it.

        feats_list: list of feature lists for a single game play sequence
        reward:  final reward for the game in terms of the True
        """

        self.init_episode()

        for fidx, features in enumerate(feats_list[:-2]):

            score_tp1 = self.predict(feats_list[fidx + 1])
            self.td_back_prop(features, score_tp1, 0)

        score_tp1 = self.predict(feats_list[-1])
        self.td_back_prop(feats_list[-2], score_tp1, reward)


    def write_file(self, nbr=0, extra_data=''):
        """Output the neural network. If nbr is not 0, add the number
        to the filename.

        Extra data is so that the features can be added to the file.
        """

        # pylint: disable=bad-builtin
        # map is clearer and shorter

        if nbr:
            filename = self.basepath + str(nbr) + '.csv'
        else:
            filename = self.basepath + '.csv'
        # print(f'Writing file {filename}')

        with open(filename, 'w', encoding='utf-8') as file:

            headline = f'{self.nbr_inputs}, {self.nbr_hiddens}'
            print(headline, file=file)
            print(extra_data, file=file)

            for iidx in range(self.nbr_inputs):
                print(', '.join(map(str,
                                    self.input_weights[iidx][:])),
                      file=file)

            print(', '.join(map(str, self.hidden_weights)), file=file)

            print(TRAIN_CYCLES, self.train_cycles, sep=',', file=file)

            print('learn_rates,', ', '.join(map(str, self.prm.learn_rates)),
                  file=file)
            print('momentum,', self.prm.momentum, file=file)

            print('hidden_xfer,', self.prm.hidden_xfer_name, file=file)
            print('output_xfer,', self.prm.output_xfer_name, file=file)

            print('nstate_discount,', self.prm.nstate_discount, file=file)
            print('time_discount,', self.prm.time_discount, file=file)
            print('explotation,', self.prm.explotation, file=file)


    def read_file(self):
        """Read the neural network from a file.

        Return the extra data line (second line of the file)."""

        filename = self.basepath + '.csv'

        with open(filename, 'r', encoding='utf-8') as file:
            lines = file.readlines()

        self.nbr_inputs, self.nbr_hiddens = parse_ints(lines[0])
        self.create_arrays(init_weights=False)

        input_weights = []
        for iidx in range(self.nbr_inputs):
            input_weights += [parse_floats(lines[iidx + 2])]
        self.input_weights = np.array(input_weights)

        self.hidden_weights = np.array(
            parse_floats(lines[self.nbr_inputs + 2]))

        cycles = parse_strings(lines[self.nbr_inputs + 3])
        if cycles[0] == TRAIN_CYCLES:
            try:
                self.train_cycles = int(cycles[1])
            except ValueError:
                print('Train cycles reset to 0.')
                self.train_cycles = 0

        print(f'Reloaded nnet from {filename}')

        return parse_strings(lines[1])


    @staticmethod
    def config_file_avail(basepath):
        """Determine if there is a network specification file
        available.
        Name format matches that above in write_file and read_file."""

        dirname, gfilename = os.path.split(basepath)
        basename, _ = os.path.splitext(gfilename)

        filename = dirname + '/' + basename + '.csv'
        return os.path.isfile(filename)






# TODO  finish  ReTempDiffNNet2

class ReTempDiffNNet2(ReTempDiffNNet):
    """REinforcement learning via TEMPoral DIFFerence with
    a Neural NETwork estimator.

    A single layer RLTD. Only the required and repetitive
    methods are overridden."""

    def __init__(self, basepath, nbr_inputs=10, rltd_params=None):

        super().__init__(basepath, nbr_inputs, nbr_hiddens=1,
                         rltd_params=rltd_params)


    def create_arrays(self, init_weights):
        """Create the arrays.

        input_weights and ih_delta are now 1d arrays."""

        if init_weights:
            self.input_weights =  np.array(
                [rand_weight() for _ in range(self.nbr_inputs)])

            self.train_cycles = 0

        self.o_ifld = 0.0
        self.o_nout = 0.0

        self.ih_deltaw = np.zeros(self.nbr_inputs)
        self.gih = np.zeros(self.nbr_inputs)


    def feed_forward(self, features):
        """Compute the prediction keeping intermediate computations
        for each node."""

        self.o_ifld = np.matmul(features, self.input_weights)
        self.o_nout = self.output_xfer.xfer(self.o_ifld)


    def td_back_prop(self, features_t, score_tp1, reward_tp1):
        """Do the temporal difference back propagation."""

        # compute current score and fill intermediate feed forward values
        score_t = self.predict(features_t)
        tdiff = (reward_tp1
                 + self.prm.nstate_discount * score_tp1
                 - score_t)

        # compute hidden/output layer weight deltas
        gradient = self.output_xfer.xfer_prime(self.o_ifld)

        self.gho = gradient * self.o_nout + self.prm.time_discount * self.gho
        self.ih_deltaw = (self.prm.momentum * self.ih_deltaw
                          + self.prm.learn_rates[1] * tdiff * self.gho)

        # apply weight deltas
        self.input_weights += self.ih_deltaw
