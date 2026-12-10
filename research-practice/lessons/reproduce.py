"""Reproduce the three short Unit 1 toy experiments with Python 3."""

from random import Random
from statistics import fmean, pstdev


def batch_loss_spread(batch_size):
    rng = Random(20261210)
    means = []
    for _ in range(8192):
        high_loss_count = sum(rng.getrandbits(1) for _ in range(batch_size))
        means.append(1 + 2 * high_loss_count / batch_size)
    return pstdev(means)


def final_quadratic_loss(learning_rate, momentum):
    x = 1.0
    velocity = 0.0
    for _ in range(3):
        velocity = momentum * velocity + x
        x -= learning_rate * velocity
    return x * x / 2


def test_coin_forecast(training_size):
    rng = Random(312)
    errors = []
    for _ in range(8192):
        heads = sum(rng.getrandbits(1) for _ in range(training_size))
        prediction = 2 * heads / training_size - 1
        # Exact expectation over the two equally likely fresh labels.
        errors.append(((prediction + 1) ** 2 + (prediction - 1) ** 2) / 2)
    return fmean(errors)


if __name__ == "__main__":
    print("Batch size / standard deviation of batch means")
    for size in (4, 16, 64):
        print(size, f"{batch_loss_spread(size):.3f}")

    print("Learning rate / final plain loss / final momentum loss")
    for rate in (0.05, 0.20, 0.80):
        print(rate, *(f"{final_quadratic_loss(rate, m):.6f}" for m in (0, 0.9)))

    print("Training examples / mean test error")
    for size in (4, 8, 16, 64):
        print(size, f"{test_coin_forecast(size):.3f}")
