// Copyright (c) 2014-2016 The Bitcoin Core developers
// Copyright (c) 2017-2019 The Raven Core developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include "chainparams.h"
#include "validation.h"
#include "primitives/block.h"
#include "net.h"

#include "test/test_raven.h"

#include <limits>

#include <boost/signals2/signal.hpp>
#include <boost/test/unit_test.hpp>

BOOST_FIXTURE_TEST_SUITE(main_tests, TestingSetup)

    // Nember schedule: 25 NEMB, halving every interval, never below 1 NEMB.
    static void TestBlockSubsidyHalvings(const Consensus::Params &consensusParams)
    {
        const int interval = consensusParams.nSubsidyHalvingInterval;
        const CAmount expected[] = {
            25 * COIN,              // halving 0
            1250000000,             // 12.5
            625000000,              // 6.25
            312500000,              // 3.125
            156250000,              // 1.5625
        };
        for (int h = 0; h < 5; h++) {
            BOOST_CHECK_EQUAL(GetBlockSubsidy(h * interval, consensusParams), expected[h]);
            BOOST_CHECK_EQUAL(GetBlockSubsidy((h + 1) * interval - 1, consensusParams), expected[h]);
        }
        // From the 5th halving on (25 / 32 < 1) the 1 NEMB tail reward applies forever.
        for (int h = 5; h < 70; h++) {
            BOOST_CHECK_EQUAL(GetBlockSubsidy(h * interval, consensusParams), 1 * COIN);
        }
        BOOST_CHECK_EQUAL(GetBlockSubsidy(std::numeric_limits<int>::max(), consensusParams), 1 * COIN);
    }

    static void TestBlockSubsidyHalvings(int nSubsidyHalvingInterval)
    {
        Consensus::Params consensusParams;
        consensusParams.nSubsidyHalvingInterval = nSubsidyHalvingInterval;
        TestBlockSubsidyHalvings(consensusParams);
    }

    BOOST_AUTO_TEST_CASE(block_subsidy_test)
    {
        BOOST_TEST_MESSAGE("Running Block Subsidy Test");

        const auto chainParams = CreateChainParams(CBaseChainParams::MAIN);
        BOOST_CHECK_EQUAL(chainParams->GetConsensus().nSubsidyHalvingInterval, 2102400);
        Consensus::Params noSlowStart = chainParams->GetConsensus();
        noSlowStart.nSubsidySlowStartInterval = 0;
        TestBlockSubsidyHalvings(noSlowStart); // As in main, without the slow start
        TestBlockSubsidyHalvings(150); // As in regtest
        TestBlockSubsidyHalvings(1000); // Just another interval
    }

    BOOST_AUTO_TEST_CASE(subsidy_limit_test)
    {
        BOOST_TEST_MESSAGE("Running Subsidy Limit Test");

        // Supply after 20 years (5 halvings) is 25 * 2,102,400 * (1 + 1/2 + 1/4 + 1/8 + 1/16)
        // = 101,835,000 NEMB; afterwards it grows by 1 NEMB per block.
        // The slow start only lowers the supply; it is checked on its own below.
        const auto chainParams = CreateChainParams(CBaseChainParams::MAIN);
        Consensus::Params params = chainParams->GetConsensus();
        params.nSubsidySlowStartInterval = 0;
        const int interval = params.nSubsidyHalvingInterval;
        CAmount nSum = 0;
        for (int nHeight = 0; nHeight < 5 * interval; nHeight += 100)
        {
            CAmount nSubsidy = GetBlockSubsidy(nHeight, params);
            BOOST_CHECK(nSubsidy <= 25 * COIN);
            nSum += nSubsidy * 100;
            BOOST_CHECK(MoneyRange(nSum));
        }
        BOOST_CHECK_EQUAL(nSum, (CAmount)101835000 * COIN);

        // 1,000 years of tail reward still stays inside MoneyRange.
        CAmount nTail = GetBlockSubsidy(5 * interval, params) * (CAmount)525600 * 1000;
        BOOST_CHECK(MoneyRange(nSum + nTail));
    }

    // Nember slow start: on mainnet and testnet the reward grows linearly from
    // 0 to 25 NEMB over the first 20,160 blocks; regtest has no slow start.
    BOOST_AUTO_TEST_CASE(subsidy_slow_start_test)
    {
        for (const std::string& chain : {CBaseChainParams::MAIN, CBaseChainParams::TESTNET}) {
            const auto chainParams = CreateChainParams(chain);
            const Consensus::Params& params = chainParams->GetConsensus();
            const int ramp = params.nSubsidySlowStartInterval;
            BOOST_CHECK_EQUAL(ramp, 20160);

            BOOST_CHECK_EQUAL(GetBlockSubsidy(0, params), 0);
            BOOST_CHECK_EQUAL(GetBlockSubsidy(1, params), 25 * COIN / ramp);  // 0.00124007 NEMB
            BOOST_CHECK_EQUAL(GetBlockSubsidy(ramp / 2, params), 25 * COIN / 2);
            BOOST_CHECK(GetBlockSubsidy(ramp - 1, params) < 25 * COIN);
            BOOST_CHECK_EQUAL(GetBlockSubsidy(ramp, params), 25 * COIN);
            BOOST_CHECK_EQUAL(GetBlockSubsidy(params.nSubsidyHalvingInterval, params), 1250000000);

            // The reward never falls while ramping up.
            CAmount nPrev = 0, nRamp = 0;
            for (int h = 0; h < ramp; h++) {
                CAmount nSubsidy = GetBlockSubsidy(h, params);
                BOOST_CHECK(nSubsidy >= nPrev);
                nPrev = nSubsidy;
                nRamp += nSubsidy;
            }
            // The ramp pays about half of the full reward: 252,000 NEMB less in total.
            BOOST_CHECK(nRamp <= (CAmount)25 * COIN * (ramp - 1) / 2);
            BOOST_CHECK(nRamp > (CAmount)25 * COIN * (ramp - 1) / 2 - ramp);
            // The first 2,000 blocks (where difficulty is still catching up)
            // pay under 2,500 NEMB in total instead of 50,000.
            CAmount nFirst = 0;
            for (int h = 0; h < 2000; h++)
                nFirst += GetBlockSubsidy(h, params);
            BOOST_CHECK(nFirst < 2500 * COIN);
        }
        const auto regtest = CreateChainParams(CBaseChainParams::REGTEST);
        BOOST_CHECK_EQUAL(regtest->GetConsensus().nSubsidySlowStartInterval, 0);
        BOOST_CHECK_EQUAL(GetBlockSubsidy(1, regtest->GetConsensus()), 25 * COIN);
    }

    // Nember: each network has its own genesis block, mined with X16R, and
    // KAWPOW starts one second later, i.e. from block 1 (regtest stays on X16R).
    BOOST_AUTO_TEST_CASE(nember_genesis_test)
    {
        const struct { std::string chain; const char* hash; const char* merkle; bool kawpow; uint32_t time; } nets[] = {
            {CBaseChainParams::MAIN, "00000010b16f7627ed7a7f1459fbffb84426f4aa49f04950940e400309fa2aa1",
                                     "60e8017a69f5f6bd3765d4afab9029d245ba71523e2fb0fa5aa5c984687e921c", true, 1796230800u},
            {CBaseChainParams::TESTNET, "00000074ff21c81acbf69c542b1c7168c983973c9c540d1d65582ce431345772",
                                        "f9c10c3208eab5cd0d2881c33ca5cdb25afa32281f44eb9507fabd972e96bc0a", true, 1795737600u},
            {CBaseChainParams::REGTEST, "7b374645eea5f69e4e55c86b8f7bedb55ee7700302643e4805b72262f29e888e",
                                        "53189cac572288aa97280a4a8b55f966b935d75eaf650a67c1ecc990ed3ca14c", false, 1795737600u},
        };
        for (const auto& n : nets) {
            const auto params = CreateChainParams(n.chain);
            const CBlock& genesis = params->GenesisBlock();
            BOOST_CHECK_EQUAL(genesis.GetX16RHash().GetHex(), n.hash);
            BOOST_CHECK_EQUAL(params->GetConsensus().hashGenesisBlock.GetHex(), n.hash);
            BOOST_CHECK_EQUAL(genesis.hashMerkleRoot.GetHex(), n.merkle);
            BOOST_CHECK_EQUAL(genesis.nTime, n.time);
            BOOST_CHECK_EQUAL(genesis.vtx[0]->vout[0].nValue, 25 * COIN);
            BOOST_CHECK(genesis.vtx[0]->vout[0].scriptPubKey.IsUnspendable());
            if (n.kawpow) {
                BOOST_CHECK_EQUAL(nKAWPOWActivationTime, genesis.nTime + 1);
                BOOST_CHECK(params->GetConsensus().kawpowLimit == params->GetConsensus().powLimit);
            }
        }
        SelectParams(CBaseChainParams::MAIN); // CreateChainParams changes globals; restore the suite's chain
    }

    bool ReturnFalse()
    { return false; }

    bool ReturnTrue()
    { return true; }

    BOOST_AUTO_TEST_CASE(combiner_all_test)
    {
        BOOST_TEST_MESSAGE("Running Combiner All Test");

        boost::signals2::signal<bool(), CombinerAll> Test;
        BOOST_CHECK(Test());
        Test.connect(&ReturnFalse);
        BOOST_CHECK(!Test());
        Test.connect(&ReturnTrue);
        BOOST_CHECK(!Test());
        Test.disconnect(&ReturnFalse);
        BOOST_CHECK(Test());
        Test.disconnect(&ReturnTrue);
        BOOST_CHECK(Test());
    }

BOOST_AUTO_TEST_SUITE_END()
