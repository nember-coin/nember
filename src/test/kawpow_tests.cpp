// Copyright (c) 2019 Veil developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.


#include <test/test_raven.h>

#include <boost/test/unit_test.hpp>

#include <crypto/ethash/lib/ethash/endianness.hpp>
#include <crypto/ethash/include/ethash/progpow.hpp>

#include "crypto/ethash/helpers.hpp"
#include "crypto/ethash/progpow_test_vectors.hpp"

#include <array>

BOOST_FIXTURE_TEST_SUITE(kawpow_tests, BasicTestingSetup)

BOOST_AUTO_TEST_CASE(kawpow_l1_cache)
{
    auto& context = get_ethash_epoch_context_0();

    constexpr auto test_size = 20;
    std::array<uint32_t, test_size> cache_slice;
    for (size_t i = 0; i < cache_slice.size(); ++i)
    cache_slice[i] = ethash::le::uint32(context.l1_cache[i]);

    const std::array<uint32_t, test_size> expected{
        {748549697, 3331065963, 3514840656, 1103566818, 2899313530, 1226810357,
         1592229098, 2686523740, 1952312509, 1408337151, 1005984045, 1690524774,
         308888437, 1537866607, 2227726530, 3637287154, 1038961961, 3098191032,
         3677750263, 1539009411}};  // EmberPow epoch 0
    int i = 0;
    for (auto item : cache_slice) {
        BOOST_CHECK(item == expected[i]);
        i++;
    }
}

BOOST_AUTO_TEST_CASE(kawpow_hash_empty)
{
    auto& context = get_ethash_epoch_context_0();

    int count = 1000;
    ethash_result result;
    while (count > 0) {
        result = progpow::hash(context, count, {}, 0);
        --count;
    }

    const auto mix_hex = "28905232da27db5987bfd3ab5203bc53cd3deeb2080f78eae0e4d8702be87610";
    const auto final_hex = "507a1a66cf214b0183ed9a29adb7d87d32b330fb49f4f18ed209d7dc50f13792";
    BOOST_CHECK_EQUAL(to_hex(result.mix_hash), mix_hex);
    BOOST_CHECK_EQUAL(to_hex(result.final_hash), final_hex);
}

BOOST_AUTO_TEST_CASE(kawpow_hash_30000)
{
    const int block_number = 30000;
    const auto header =
            to_hash256("ffeeddccbbaa9988776655443322110000112233445566778899aabbccddeeff");
    const uint64_t nonce = 0x123456789abcdef0;

    auto context = ethash::create_epoch_context(ethash::get_epoch_number(block_number));

    const auto result = progpow::hash(*context, block_number, header, nonce);
    const auto mix_hex = "80560510238abae4c670f4001249644895e4d55d73075e8a23d0d189099dc43d";
    const auto final_hex = "e6e00941b0bf1b8390eae218831943aea964d4dd388db01fb2757251489458cd";
    BOOST_CHECK_EQUAL(to_hex(result.mix_hash), mix_hex);
    BOOST_CHECK_EQUAL(to_hex(result.final_hash), final_hex);

}

BOOST_AUTO_TEST_CASE(kawpow_hash_and_verify)
{
    ethash::epoch_context_ptr context{nullptr, nullptr};

    for (auto& t : progpow_hash_test_cases)
    {
        const auto epoch_number = ethash::get_epoch_number(t.block_number);
        if (!context || context->epoch_number != epoch_number)
            context = ethash::create_epoch_context(epoch_number);

        const auto header_hash = to_hash256(t.header_hash_hex);
        const auto nonce = std::stoull(t.nonce_hex, nullptr, 16);
        const auto result = progpow::hash(*context, t.block_number, header_hash, nonce);
        BOOST_CHECK_EQUAL(to_hex(result.mix_hash), t.mix_hash_hex);
        BOOST_CHECK_EQUAL(to_hex(result.final_hash), t.final_hash_hex);

        auto success = progpow::verify(
                *context, t.block_number, header_hash, result.mix_hash, nonce, result.final_hash);
        BOOST_CHECK(success);

        auto lower_boundary = result.final_hash;
        --lower_boundary.bytes[31];
        auto final_failure = progpow::verify(
                *context, t.block_number, header_hash, result.mix_hash, nonce, lower_boundary);
        BOOST_CHECK(!final_failure);

        auto different_mix = result.mix_hash;
        ++different_mix.bytes[7];
        auto mix_failure = progpow::verify(
                *context, t.block_number, header_hash, different_mix, nonce, result.final_hash);
        BOOST_CHECK(!mix_failure);
    }
}

BOOST_AUTO_TEST_CASE(kawpow_search)
{
    auto ctxp = ethash::create_epoch_context_full(0);
    auto& ctx = *ctxp;
    auto& ctxl = reinterpret_cast<const ethash::epoch_context&>(ctx);

    auto boundary = to_hash256("00ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    // EmberPow: nonces 1000-1099 hold no solution for this boundary.
    auto sr = progpow::search(ctx, 0, {}, boundary, 1000, 100);
    auto srl = progpow::search_light(ctxl, 0, {}, boundary, 1000, 100);

    BOOST_CHECK(sr.mix_hash == ethash::hash256{});
    BOOST_CHECK(sr.final_hash == ethash::hash256{});
    BOOST_CHECK(sr.nonce == 0x0);
    BOOST_CHECK(sr.mix_hash == srl.mix_hash);
    BOOST_CHECK(sr.final_hash == srl.final_hash);
    BOOST_CHECK(sr.nonce == srl.nonce);

    // Switch it to a different starting nonce and find another solution
    sr = progpow::search(ctx, 0, {}, boundary, 300, 100);
    srl = progpow::search_light(ctxl, 0, {}, boundary, 300, 100);

    BOOST_CHECK(sr.mix_hash != ethash::hash256{});
    BOOST_CHECK(sr.final_hash != ethash::hash256{});
    BOOST_CHECK(sr.nonce == 385);
    BOOST_CHECK(sr.mix_hash == srl.mix_hash);
    BOOST_CHECK(sr.final_hash == srl.final_hash);
    BOOST_CHECK(sr.nonce == srl.nonce);

    auto r = progpow::hash(ctx, 0, {}, 385);
    BOOST_CHECK(sr.final_hash == r.final_hash);
    BOOST_CHECK(sr.mix_hash == r.mix_hash);
}

BOOST_AUTO_TEST_CASE(emberpow_fixed_dag_and_seed)
{
    // The DAG and light cache never grow: always the ethash sizes of epoch 192.
    for (int epoch : {0, 1, 192, 1000, 1401, 29999, 100000}) {
        BOOST_CHECK_EQUAL(ethash::calculate_full_dataset_num_items(epoch), 20971507);
        BOOST_CHECK_EQUAL(ethash::calculate_light_cache_num_items(epoch), 655357);
    }
    BOOST_CHECK_EQUAL(ethash::get_full_dataset_size(20971507), 2684352896ULL);  // 2.5 GiB
    BOOST_CHECK_EQUAL(ethash::get_light_cache_size(655357), 41942848ULL);       // 40 MiB

    // The seed chain starts at keccak256("Nember"), not at 32 zero bytes.
    BOOST_CHECK_EQUAL(to_hex(ethash::calculate_epoch_seed(0)),
        "365192176ad66433db1f0fb78263a0546db6647a964ba5c7b15d702c35fa7695");
    BOOST_CHECK_EQUAL(to_hex(ethash::calculate_epoch_seed(1)),
        "94b52135dac97de9b614621d48ecdfd40078eba5070bf40e5b6b3230c194720e");
    for (int epoch : {0, 1, 2, 1401})
        BOOST_CHECK_EQUAL(ethash::find_epoch_number(ethash::calculate_epoch_seed(epoch)), epoch);

    // Ravencoin's epoch 0 and epoch 1 seeds are not Nember seeds.
    BOOST_CHECK_EQUAL(ethash::find_epoch_number(ethash::hash256{}), -1);
    BOOST_CHECK_EQUAL(ethash::find_epoch_number(
        to_hash256("290decd9548b62a8d60345a988386fc84ba6bc95484008f6362f93160ef3e563")), -1);
}

BOOST_AUTO_TEST_SUITE_END()