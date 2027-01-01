// Author: Rajib Dash
//
// Network and users with random values, for tests and time measurements. The number of steps of
// a forecast does not depend on the weights, so no trained model is needed.
#ifndef SECURE_ISAC_RANDOM_USERS_HPP
#define SECURE_ISAC_RANDOM_USERS_HPP

#include <random>
#include <vector>

#include "forecast_pool.hpp"

struct RandomNetwork {
    explicit RandomNetwork(int size) : units(size) {}

    std::vector<float> matrix(int rows, int columns) {
        std::uniform_real_distribution<float> weight(-0.08F, 0.08F);
        std::vector<float> m(static_cast<size_t>(rows) * static_cast<size_t>(columns));
        for (float& v : m) v = weight(random);
        return m;
    }
    bc_gru view() const {
        return {units, units, input.data(), bias.data(), state.data(), bias.data(),
                dense.data(), bias.data(), out.data(), bias.data(), -100.0F, 15.0F, 1.0F, 0.5F,
                15.0F};
    }

    std::mt19937 random{0};
    int units;
    std::vector<float> input = matrix(BC_GRU_INPUTS, 3 * units);
    std::vector<float> state = matrix(units, 3 * units);
    std::vector<float> dense = matrix(units + 1, units);
    std::vector<float> out = matrix(units, 2 * BC_BEAMS);
    std::vector<float> bias = matrix(1, 3 * units + 2 * BC_BEAMS);
};

// Reports of many users: four beams in each step, at a random position
struct RandomUsers {
    RandomUsers(size_t users, int32_t steps, int32_t samples) {
        std::mt19937 random(1);
        std::uniform_real_distribution<float> level(-1.0F, 1.0F);
        std::uniform_int_distribution<size_t> beam(0, BC_BEAMS - 4);
        std::normal_distribution<double> normal;
        normals.resize(static_cast<size_t>(samples) * BC_BEAMS);
        for (double& v : normals) v = normal(random);
        const size_t size = static_cast<size_t>(steps) * BC_GRU_INPUTS;
        for (size_t u = 0; u < users; ++u) {
            std::vector<float> h(size, 0.0F);
            for (size_t row = 0; row < size; row += BC_GRU_INPUTS) {
                const size_t first = beam(random);
                for (size_t b = first; b < first + 4; ++b) {
                    h[row + b] = level(random);
                    h[row + BC_BEAMS + b] = 1.0F;
                }
                h[row + 2 * BC_BEAMS] = 0.1F;
            }
            histories.push_back(std::move(h));
        }
        for (const auto& h : histories) {
            inputs.push_back({h.data(), steps, 0.014F, INT64_MAX, normals.data()});
        }
    }

    std::vector<double> normals;
    std::vector<std::vector<float>> histories;
    std::vector<UserInput> inputs;
};

#endif
