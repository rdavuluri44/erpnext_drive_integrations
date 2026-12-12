// ---------------------------------------------------------------------------------------------------------------
// FaceLab: the 8-bit Lab conversions, their tables, softfloat's cbrt, exp, log and pow, and CLAHE.
// Ported from OpenCV 5.0.0 (the opencv/opencv repository, tag 5.0.0; Apache License 2.0, with BSD-3-Clause
// portions), files: modules/imgproc/src/color_lab.cpp, modules/imgproc/src/clahe.cpp, modules/core/src/softfloat.cpp.
// Changed by unformat.in, 1 December 2026: translated from C++ to Kotlin, reduced to the cases this app uses;
// the results are checked against OpenCV 5.0.0 itself (FaceImageTest). Each file's copyright lines, conditions
// and disclaimer follow word for word; only the lines that carry a web address are left out here. The full
// notices, with their addresses, are in mobile-native/THIRD-PARTY-NOTICES.md.
// OpenCV 5.0.0's top-level COPYRIGHT file (Apache-2.0, section 4(c)) is there too, word for word.
// ---------------------------------------------------------------------------------------------------------------
//
// ===== modules/imgproc/src/color_lab.cpp =====
//
// // This file is part of OpenCV project.
// // It is subject to the license terms in the LICENSE file found in the top-level directory
// // [of OpenCV 5.0.0; address in THIRD-PARTY-NOTICES.md]
//
// /********************************* COPYRIGHT NOTICE *******************************\
//   The function for RGB to Lab conversion is based on the MATLAB script
//   RGB2Lab.m translated by Mark Ruzon from C code by Yossi Rubner, 23 September 1997.
// \**********************************************************************************/
//
// ===== modules/imgproc/src/clahe.cpp =====
//
// /*M///////////////////////////////////////////////////////////////////////////////////////
// //
// //  IMPORTANT: READ BEFORE DOWNLOADING, COPYING, INSTALLING OR USING.
// //
// //  By downloading, copying, installing or using the software you agree to this license.
// //  If you do not agree to this license, do not download, install,
// //  copy or use the software.
// //
// //
// //                           License Agreement
// //                For Open Source Computer Vision Library
// //
// // Copyright (C) 2013, NVIDIA Corporation, all rights reserved.
// // Copyright (C) 2014, Itseez Inc., all rights reserved.
// // Third party copyrights are property of their respective owners.
// //
// // Redistribution and use in source and binary forms, with or without modification,
// // are permitted provided that the following conditions are met:
// //
// //   * Redistribution's of source code must retain the above copyright notice,
// //     this list of conditions and the following disclaimer.
// //
// //   * Redistribution's in binary form must reproduce the above copyright notice,
// //     this list of conditions and the following disclaimer in the documentation
// //     and/or other materials provided with the distribution.
// //
// //   * The name of the copyright holders may not be used to endorse or promote products
// //     derived from this software without specific prior written permission.
// //
// // This software is provided by the copyright holders and contributors "as is" and
// // any express or implied warranties, including, but not limited to, the implied
// // warranties of merchantability and fitness for a particular purpose are disclaimed.
// // In no event shall the copyright holders or contributors be liable for any direct,
// // indirect, incidental, special, exemplary, or consequential damages
// // (including, but not limited to, procurement of substitute goods or services;
// // loss of use, data, or profits; or business interruption) however caused
// // and on any theory of liability, whether in contract, strict liability,
// // or tort (including negligence or otherwise) arising in any way out of
// // the use of this software, even if advised of the possibility of such damage.
// //
// //M*/
//
// ===== modules/core/src/softfloat.cpp =====
//
// // This file is part of OpenCV project.
// // It is subject to the license terms in the LICENSE file found in the top-level directory
// // [of OpenCV 5.0.0; address in THIRD-PARTY-NOTICES.md]
//
// // This file is based on files from packages softfloat and fdlibm
// // issued with the following licenses:
//
// /*============================================================================
//
// This C source file is part of the SoftFloat IEEE Floating-Point Arithmetic
// Package, Release 3c, by John R. Hauser.
//
// Copyright 2011, 2012, 2013, 2014, 2015, 2016, 2017 The Regents of the
// University of California.  All rights reserved.
//
// Redistribution and use in source and binary forms, with or without
// modification, are permitted provided that the following conditions are met:
//
//  1. Redistributions of source code must retain the above copyright notice,
//     this list of conditions, and the following disclaimer.
//
//  2. Redistributions in binary form must reproduce the above copyright notice,
//     this list of conditions, and the following disclaimer in the documentation
//     and/or other materials provided with the distribution.
//
//  3. Neither the name of the University nor the names of its contributors may
//     be used to endorse or promote products derived from this software without
//     specific prior written permission.
//
// THIS SOFTWARE IS PROVIDED BY THE REGENTS AND CONTRIBUTORS "AS IS", AND ANY
// EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED
// WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE, ARE
// DISCLAIMED.  IN NO EVENT SHALL THE REGENTS OR CONTRIBUTORS BE LIABLE FOR ANY
// DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES
// (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
// LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND
// ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT
// (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
// SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
//
// =============================================================================*/
//
// // FDLIBM licenses:
//
// /*
//  * ====================================================
//  * Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
//  *
//  * Developed at SunSoft, a Sun Microsystems, Inc. business.
//  * Permission to use, copy, modify, and distribute this
//  * software is freely granted, provided that this notice
//  * is preserved.
//  * ====================================================
//  */
//
// /*
//  * ====================================================
//  * Copyright (C) 2004 by Sun Microsystems, Inc. All rights reserved.
//  *
//  * Permission to use, copy, modify, and distribute this
//  * software is freely granted, provided that this notice
//  * is preserved.
//  * ====================================================
//  */
// ---------------------------------------------------------------------------------------------------------------
package com.example.erp.face

import kotlin.math.floor
import kotlin.math.ln

/**
 * Trial.kt's dim-light brightening without OpenCV (MD, 1 Dec 2026: "1 a", step 4 option a), ported from OpenCV 5.0's
 * source (modules/imgproc/src/color_lab.cpp, clahe.cpp and modules/core/src/softfloat.cpp at the 5.0.0 tag): the 8-bit,
 * bit-exact paths of COLOR_RGB2Lab and COLOR_Lab2RGB with their tables built as OpenCV builds them (softfloat's own cube
 * root and power, whose arithmetic is IEEE's, so Kotlin's Float and Double give the same results), CLAHE(2.0, 8 x 8) on
 * the lightness, and the gamma table of brighten(). FaceImageTest: every one of the 2^24 colours and of the 2^24 Lab
 * triples, and 200 seeded frames, byte for byte as opencv-python 5.0.0.
 */
internal object FaceLab {
    private const val LAB_SHIFT = 12
    private const val GAMMA_SHIFT = 3
    private const val LAB_SHIFT2 = LAB_SHIFT + GAMMA_SHIFT
    private const val INV_GAMMA_SHIFT = 12
    private const val LUT_BASE = 1 shl 14
    private const val MIN_AB = -8145

    private val D65 = doubleArrayOf(Double.fromBits(0x3fee6a22b3892ee8L), 1.0, Double.fromBits(0x3ff16b8950763a19L))
    private val RGB_TO_XYZ = longArrayOf(
        0x3fda65a14488c60dL, 0x3fd6e297396d0918L, 0x3fc71819d2391d58L,
        0x3fcb38cda6e75ff6L, 0x3fe6e297396d0918L, 0x3fb279aae6c8f755L,
        0x3f93cc4ac6cdaf4bL, 0x3fbe836eb4e98138L, 0x3fee68427418d691L,
    ).map { Double.fromBits(it) }
    private val XYZ_TO_RGB = longArrayOf(
        0x4009ec804102ff8fL, -0x400767d566cf41f2L, -0x40201800a7c5ac47L,
        -0x4010fbdad7518b0dL, 0x3ffe040f23897204L, 0x3fa546d3f9e7b80bL,
        0x3fac7de5082cf52cL, -0x4035e1eb4202d9cfL, 0x3ff0eabef06b3786L,
    ).map { Double.fromBits(it) }

    /** cvRound of a float or a double: to the nearest, halves to even. */
    private fun round(v: Double) = Math.rint(v).toInt()

    // ---- softfloat's f32_cbrt and f64_pow (through f64_exp and f64_log), line by line ----

    private fun cbrt(x: Float): Float {
        if (x.isNaN()) return Float.NaN
        if (x.isInfinite()) return x
        val v = x.toRawBits()
        val s = v ushr 31
        var ex = ((v ushr 23) and 0xff) - 127
        var shx = ex % 3
        shx -= if (shx >= 0) 3 else 0
        ex = (ex - shx) / 3 - 1
        var fr = Double.fromBits(((shx + 1023).toLong() shl 52) + ((v and 0x7fffff).toLong() shl 29))
        fr = ((((A1 * fr + A2) * fr + A3) * fr + A4) * fr + A5) / ((((A6 * fr + A7) * fr + A8) * fr + A9) * fr + 1.0)
        return if (v and 0x7fffffff != 0) {
            Float.fromBits((s shl 31) + ((ex + 127) shl 23) + ((fr.toRawBits() and 0xFFFFFFFFFFFFFL) ushr 29).toInt())
        } else 0f
    }

    private val A1 = Double.fromBits(0x4046a09e6653ba70L)
    private val A2 = Double.fromBits(0x406808f46c6116e0L)
    private val A3 = Double.fromBits(0x405dca97439cae14L)
    private val A4 = Double.fromBits(0x402add70d2827500L)
    private val A5 = Double.fromBits(0x3fc4f15f83f55d2dL)
    private val A6 = Double.fromBits(0x402d9e20660edb21L)
    private val A7 = Double.fromBits(0x4062ff15c0285815L)
    private val A8 = Double.fromBits(0x406510d06a8112ceL)
    private val A9 = Double.fromBits(0x4040fecbc9e2c375L)

    private val EXP_A0 = Double.fromBits(0x3f83ce0f3e46f431L)
    private val EXP_PRE = Double.fromBits(0x3ff71547652b82feL) * (1 shl 6)
    private const val EXP_POST = 1.0 / (1 shl 6)
    private const val EXP_MAX = 3000.0 * (1 shl 6)
    private val E5 = 1.0 / EXP_A0
    private val E4 = Double.fromBits(0x3fe62e42fefa39f1L) / EXP_A0
    private val E3 = Double.fromBits(0x3fcebfbdff82a45aL) / EXP_A0
    private val E2 = Double.fromBits(0x3fac6b08d81fec75L) / EXP_A0
    private val E1 = Double.fromBits(0x3f83b2a72b4f3cd3L) / EXP_A0
    private val E0 = Double.fromBits(0x3f55e7aa1566c2a4L) / EXP_A0
    private val LN2 = Double.fromBits(0x3fe62e42fefa39efL)

    private fun exp(x: Double): Double {
        if (x.isNaN()) return Double.NaN
        if (x.isInfinite()) return if (x > 0) x else 0.0
        val e = ((x.toRawBits() ushr 52) and 0x7ff).toInt()
        var x0 = if (e > 1023 + 10) (if (x.toRawBits() < 0) -EXP_MAX else EXP_MAX) else x * EXP_PRE
        val val0 = round(x0)
        val t = ((val0 shr 6) + 1023).coerceIn(0, 2047)
        val buf = Double.fromBits(t.toLong() shl 52)
        x0 = (x0 - Math.rint(x0)) * EXP_POST
        return buf * EXP_A0 * Double.fromBits(EXP_TAB[val0 and 63]) * (((((E0 * x0 + E1) * x0 + E2) * x0 + E3) * x0 + E4) * x0 + E5)
    }

    private fun log(x: Double): Double {
        if (x.isNaN() || x < 0) return Double.NaN
        if (x == 0.0) return Double.NEGATIVE_INFINITY
        val bits = x.toRawBits()
        val h0 = ((bits ushr 44) and 255).toInt()
        val buf = Double.fromBits((1023L shl 52) or (bits and ((1L shl 44) - 1))) - 1.0
        var x0 = buf * Double.fromBits(LOG_TAB[2 * h0 + 1])
        if (h0 == 255) x0 += -1.0 / 512
        val xq = x0 * x0
        return LN2 * (((bits ushr 52) and 0x7ff).toInt() - 1023).toDouble() + Double.fromBits(LOG_TAB[2 * h0]) +
            (((L0 * xq + L2) * xq + L4) * xq + L6) * xq + (((L1 * xq + L3) * xq + L5) * xq + 1.0) * x0
    }

    private const val L6 = -1.0 / 2
    private const val L5 = 1.0 / 3
    private const val L4 = -1.0 / 4
    private const val L3 = 1.0 / 5
    private const val L2 = -1.0 / 6
    private const val L1 = 1.0 / 7
    private const val L0 = -1.0 / 8

    /** softfloat's pow for the two powers used here (2.4 and 1 / 2.4, never whole numbers) of positive x. */
    private fun pow(x: Double, y: Double): Double = if (x == 0.0) 0.0 else exp(y * log(x))

    // softfloat.cpp expTab and icvLogTab, as they are.
    private val EXP_TAB = longArrayOf(
        0x3ff0000000000000L, 0x3ff02c9a3e778061L, 0x3ff059b0d3158574L, 0x3ff0874518759bc8L,
        0x3ff0b5586cf9890fL, 0x3ff0e3ec32d3d1a2L, 0x3ff11301d0125b51L, 0x3ff1429aaea92de0L,
        0x3ff172b83c7d517bL, 0x3ff1a35beb6fcb75L, 0x3ff1d4873168b9aaL, 0x3ff2063b88628cd6L,
        0x3ff2387a6e756238L, 0x3ff26b4565e27cddL, 0x3ff29e9df51fdee1L, 0x3ff2d285a6e4030bL,
        0x3ff306fe0a31b715L, 0x3ff33c08b26416ffL, 0x3ff371a7373aa9cbL, 0x3ff3a7db34e59ff7L,
        0x3ff3dea64c123422L, 0x3ff4160a21f72e2aL, 0x3ff44e086061892dL, 0x3ff486a2b5c13cd0L,
        0x3ff4bfdad5362a27L, 0x3ff4f9b2769d2ca7L, 0x3ff5342b569d4f82L, 0x3ff56f4736b527daL,
        0x3ff5ab07dd485429L, 0x3ff5e76f15ad2148L, 0x3ff6247eb03a5585L, 0x3ff6623882552225L,
        0x3ff6a09e667f3bcdL, 0x3ff6dfb23c651a2fL, 0x3ff71f75e8ec5f74L, 0x3ff75feb564267c9L,
        0x3ff7a11473eb0187L, 0x3ff7e2f336cf4e62L, 0x3ff82589994cce13L, 0x3ff868d99b4492edL,
        0x3ff8ace5422aa0dbL, 0x3ff8f1ae99157736L, 0x3ff93737b0cdc5e5L, 0x3ff97d829fde4e50L,
        0x3ff9c49182a3f090L, 0x3ffa0c667b5de565L, 0x3ffa5503b23e255dL, 0x3ffa9e6b5579fdbfL,
        0x3ffae89f995ad3adL, 0x3ffb33a2b84f15fbL, 0x3ffb7f76f2fb5e47L, 0x3ffbcc1e904bc1d2L,
        0x3ffc199bdd85529cL, 0x3ffc67f12e57d14bL, 0x3ffcb720dcef9069L, 0x3ffd072d4a07897cL,
        0x3ffd5818dcfba487L, 0x3ffda9e603db3285L, 0x3ffdfc97337b9b5fL, 0x3ffe502ee78b3ff6L,
        0x3ffea4afa2a490daL, 0x3ffefa1bee615a27L, 0x3fff50765b6e4540L, 0x3fffa7c1819e90d8L,
    )

    private val LOG_TAB = longArrayOf(
        0L, 0x3ff0000000000000L, 0x3f6ff00aa2b10bc0L, 0x3fefe01fe01fe020L,
        0x3f7fe02a6b106788L, 0x3fefc07f01fc07f0L, 0x3f87dc475f810a76L, 0x3fefa11caa01fa12L,
        0x3f8fc0a8b0fc03e3L, 0x3fef81f81f81f820L, 0x3f93cea44346a574L, 0x3fef6310aca0dbb5L,
        0x3f97b91b07d5b11aL, 0x3fef44659e4a4271L, 0x3f9b9fc027af9197L, 0x3fef25f644230ab5L,
        0x3f9f829b0e783300L, 0x3fef07c1f07c1f08L, 0x3fa1b0d98923d97fL, 0x3feee9c7f8458e02L,
        0x3fa39e87b9febd5fL, 0x3feecc07b301ecc0L, 0x3fa58a5bafc8e4d4L, 0x3feeae807aba01ebL,
        0x3fa77458f632dcfcL, 0x3fee9131abf0b767L, 0x3fa95c830ec8e3ebL, 0x3fee741aa59750e4L,
        0x3fab42dd711971beL, 0x3fee573ac901e574L, 0x3fad276b8adb0b52L, 0x3fee3a9179dc1a73L,
        0x3faf0a30c01162a6L, 0x3fee1e1e1e1e1e1eL, 0x3fb075983598e471L, 0x3fee01e01e01e01eL,
        0x3fb16536eea37ae0L, 0x3fede5d6e3f8868aL, 0x3fb253f62f0a1416L, 0x3fedca01dca01dcaL,
        0x3fb341d7961bd1d0L, 0x3fedae6076b981dbL, 0x3fb42edcbea646f0L, 0x3fed92f2231e7f8aL,
        0x3fb51b073f06183fL, 0x3fed77b654b82c34L, 0x3fb60658a93750c3L, 0x3fed5cac807572b2L,
        0x3fb6f0d28ae56b4bL, 0x3fed41d41d41d41dL, 0x3fb7da766d7b12ccL, 0x3fed272ca3fc5b1aL,
        0x3fb8c345d6319b20L, 0x3fed0cb58f6ec074L, 0x3fb9ab42462033acL, 0x3fecf26e5c44bfc6L,
        0x3fba926d3a4ad563L, 0x3fecd85689039b0bL, 0x3fbb78c82bb0eda1L, 0x3fecbe6d9601cbe7L,
        0x3fbc5e548f5bc743L, 0x3feca4b3055ee191L, 0x3fbd4313d66cb35dL, 0x3fec8b265afb8a42L,
        0x3fbe27076e2af2e5L, 0x3fec71c71c71c71cL, 0x3fbf0a30c01162a6L, 0x3fec5894d10d4986L,
        0x3fbfec9131dbeabaL, 0x3fec3f8f01c3f8f0L, 0x3fc0671512ca596eL, 0x3fec26b5392ea01cL,
        0x3fc0d77e7cd08e59L, 0x3fec0e070381c0e0L, 0x3fc14785846742acL, 0x3febf583ee868d8bL,
        0x3fc1b72ad52f67a0L, 0x3febdd2b899406f7L, 0x3fc2266f190a5acbL, 0x3febc4fd65883e7bL,
        0x3fc29552f81ff523L, 0x3febacf914c1bad0L, 0x3fc303d718e47fd2L, 0x3feb951e2b18ff23L,
        0x3fc371fc201e8f74L, 0x3feb7d6c3dda338bL, 0x3fc3dfc2b0ecc629L, 0x3feb65e2e3beee05L,
        0x3fc44d2b6ccb7d1eL, 0x3feb4e81b4e81b4fL, 0x3fc4ba36f39a55e5L, 0x3feb37484ad806ceL,
        0x3fc526e5e3a1b437L, 0x3feb2036406c80d9L, 0x3fc59338d9982085L, 0x3feb094b31d922a4L,
        0x3fc5ff3070a793d3L, 0x3feaf286bca1af28L, 0x3fc66acd4272ad50L, 0x3feadbe87f94905eL,
        0x3fc6d60fe719d21cL, 0x3feac5701ac5701bL, 0x3fc740f8f54037a4L, 0x3feaaf1d2f87ebfdL,
        0x3fc7ab890210d909L, 0x3fea98ef606a63beL, 0x3fc815c0a14357eaL, 0x3fea82e65130e159L,
        0x3fc87fa06520c910L, 0x3fea6d01a6d01a6dL, 0x3fc8e928de886d40L, 0x3fea574107688a4aL,
        0x3fc9525a9cf456b4L, 0x3fea41a41a41a41aL, 0x3fc9bb362e7dfb83L, 0x3fea2c2a87c51ca0L,
        0x3fca23bc1fe2b563L, 0x3fea16d3f97a4b02L, 0x3fca8becfc882f18L, 0x3fea01a01a01a01aL,
        0x3fcaf3c94e80bff2L, 0x3fe9ec8e951033d9L, 0x3fcb5b519e8fb5a4L, 0x3fe9d79f176b682dL,
        0x3fcbc286742d8cd6L, 0x3fe9c2d14ee4a102L, 0x3fcc2968558c18c0L, 0x3fe9ae24ea5510daL,
        0x3fcc8ff7c79a9a21L, 0x3fe999999999999aL, 0x3fccf6354e09c5dcL, 0x3fe9852f0d8ec0ffL,
        0x3fcd5c216b4fbb91L, 0x3fe970e4f80cb872L, 0x3fcdc1bca0abec7dL, 0x3fe95cbb0be377aeL,
        0x3fce27076e2af2e5L, 0x3fe948b0fcd6e9e0L, 0x3fce8c0252aa5a5fL, 0x3fe934c67f9b2ce6L,
        0x3fcef0adcbdc5936L, 0x3fe920fb49d0e229L, 0x3fcf550a564b7b37L, 0x3fe90d4f120190d5L,
        0x3fcfb9186d5e3e2aL, 0x3fe8f9c18f9c18faL, 0x3fd00e6c45ad501cL, 0x3fe8e6527af1373fL,
        0x3fd0402594b4d040L, 0x3fe8d3018d3018d3L, 0x3fd071b85fcd590dL, 0x3fe8bfce8062ff3aL,
        0x3fd0a324e27390e3L, 0x3fe8acb90f6bf3aaL, 0x3fd0d46b579ab74bL, 0x3fe899c0f601899cL,
        0x3fd1058bf9ae4ad5L, 0x3fe886e5f0abb04aL, 0x3fd136870293a8b0L, 0x3fe87427bcc092b9L,
        0x3fd1675cababa60eL, 0x3fe8618618618618L, 0x3fd1980d2dd4236fL, 0x3fe84f00c2780614L,
        0x3fd1c898c16999faL, 0x3fe83c977ab2beddL, 0x3fd1f8ff9e48a2f2L, 0x3fe82a4a0182a4a0L,
        0x3fd22941fbcf7965L, 0x3fe8181818181818L, 0x3fd2596010df7639L, 0x3fe8060180601806L,
        0x3fd2895a13de86a3L, 0x3fe7f405fd017f40L, 0x3fd2b9303ab89d24L, 0x3fe7e225515a4f1dL,
        0x3fd2e8e2bae11d30L, 0x3fe7d05f417d05f4L, 0x3fd31871c9544184L, 0x3fe7beb3922e017cL,
        0x3fd347dd9a987d54L, 0x3fe7ad2208e0ecc3L, 0x3fd3772662bfd85aL, 0x3fe79baa6bb6398bL,
        0x3fd3a64c556945e9L, 0x3fe78a4c8178a4c8L, 0x3fd3d54fa5c1f70fL, 0x3fe77908119ac60dL,
        0x3fd404308686a7e3L, 0x3fe767dce434a9b1L, 0x3fd432ef2a04e813L, 0x3fe756cac201756dL,
        0x3fd4618bc21c5ec2L, 0x3fe745d1745d1746L, 0x3fd49006804009d0L, 0x3fe734f0c541fe8dL,
        0x3fd4be5f957778a0L, 0x3fe724287f46debcL, 0x3fd4ec9732600269L, 0x3fe713786d9c7c09L,
        0x3fd51aad872df82dL, 0x3fe702e05c0b8170L, 0x3fd548a2c3add262L, 0x3fe6f26016f26017L,
        0x3fd5767717455a6cL, 0x3fe6e1f76b4337c7L, 0x3fd5a42ab0f4cfe1L, 0x3fe6d1a62681c861L,
        0x3fd5d1bdbf5809caL, 0x3fe6c16c16c16c17L, 0x3fd5ff3070a793d3L, 0x3fe6b1490aa31a3dL,
        0x3fd62c82f2b9c795L, 0x3fe6a13cd1537290L, 0x3fd659b57303e1f2L, 0x3fe691473a88d0c0L,
        0x3fd686c81e9b14aeL, 0x3fe6816816816817L, 0x3fd6b3bb2235943dL, 0x3fe6719f3601671aL,
        0x3fd6e08eaa2ba1e3L, 0x3fe661ec6a5122f9L, 0x3fd70d42e2789235L, 0x3fe6524f853b4aa3L,
        0x3fd739d7f6bbd006L, 0x3fe642c8590b2164L, 0x3fd7664e1239dbceL, 0x3fe63356b88ac0deL,
        0x3fd792a55fdd47a2L, 0x3fe623fa77016240L, 0x3fd7bede0a37afbfL, 0x3fe614b36831ae94L,
        0x3fd7eaf83b82afc3L, 0x3fe6058160581606L, 0x3fd816f41da0d495L, 0x3fe5f66434292dfcL,
        0x3fd842d1da1e8b17L, 0x3fe5e75bb8d015e7L, 0x3fd86e919a330ba0L, 0x3fe5d867c3ece2a5L,
        0x3fd89a3386c1425aL, 0x3fe5c9882b931057L, 0x3fd8c5b7c858b48aL, 0x3fe5babcc647fa91L,
        0x3fd8f11e873662c7L, 0x3fe5ac056b015ac0L, 0x3fd91c67eb45a83dL, 0x3fe59d61f123ccaaL,
        0x3fd947941c2116faL, 0x3fe58ed2308158edL, 0x3fd972a341135158L, 0x3fe5805601580560L,
        0x3fd99d958117e08aL, 0x3fe571ed3c506b3aL, 0x3fd9c86b02dc0862L, 0x3fe56397ba7c52e2L,
        0x3fd9f323ecbf984bL, 0x3fe5555555555555L, 0x3fda1dc064d5b995L, 0x3fe54725e6bb82feL,
        0x3fda484090e5bb0aL, 0x3fe5390948f40febL, 0x3fda72a4966bd9eaL, 0x3fe52aff56a8054bL,
        0x3fda9cec9a9a0849L, 0x3fe51d07eae2f815L, 0x3fdac718c258b0e4L, 0x3fe50f22e111c4c5L,
        0x3fdaf1293247786bL, 0x3fe5015015015015L, 0x3fdb1b1e0ebdfc5bL, 0x3fe4f38f62dd4c9bL,
        0x3fdb44f77bcc8f62L, 0x3fe4e5e0a72f0539L, 0x3fdb6eb59d3cf35dL, 0x3fe4d843bedc2c4cL,
        0x3fdb9858969310fbL, 0x3fe4cab88725af6eL, 0x3fdbc1e08b0dad0aL, 0x3fe4bd3edda68fe1L,
        0x3fdbeb4d9da71b7bL, 0x3fe4afd6a052bf5bL, 0x3fdc149ff115f026L, 0x3fe4a27fad76014aL,
        0x3fdc3dd7a7cdad4dL, 0x3fe49539e3b2d067L, 0x3fdc66f4e3ff6ff7L, 0x3fe4880522014880L,
        0x3fdc8ff7c79a9a21L, 0x3fe47ae147ae147bL, 0x3fdcb8e0744d7ac9L, 0x3fe46dce34596066L,
        0x3fdce1af0b85f3ebL, 0x3fe460cbc7f5cf9aL, 0x3fdd0a63ae721e64L, 0x3fe453d9e2c776caL,
        0x3fdd32fe7e00ebd5L, 0x3fe446f86562d9fbL, 0x3fdd5b7f9ae2c683L, 0x3fe43a2730abee4dL,
        0x3fdd83e7258a2f3eL, 0x3fe42d6625d51f87L, 0x3fddac353e2c5954L, 0x3fe420b5265e5951L,
        0x3fddd46a04c1c4a0L, 0x3fe4141414141414L, 0x3fddfc859906d5b5L, 0x3fe40782d10e6566L,
        0x3fde24881a7c6c26L, 0x3fe3fb013fb013fbL, 0x3fde4c71a8687704L, 0x3fe3ee8f42a5af07L,
        0x3fde744261d68787L, 0x3fe3e22cbce4a902L, 0x3fde9bfa659861f5L, 0x3fe3d5d991aa75c6L,
        0x3fdec399d2468cc0L, 0x3fe3c995a47babe7L, 0x3fdeeb20c640ddf4L, 0x3fe3bd60d9232955L,
        0x3fdf128f5faf06ecL, 0x3fe3b13b13b13b14L, 0x3fdf39e5bc811e5bL, 0x3fe3a524387ac822L,
        0x3fdf6123fa7028acL, 0x3fe3991c2c187f63L, 0x3fdf884a36fe9ec2L, 0x3fe38d22d366088eL,
        0x3fdfaf588f78f31eL, 0x3fe3813813813814L, 0x3fdfd64f20f61571L, 0x3fe3755bd1c945eeL,
        0x3fdffd2e0857f498L, 0x3fe3698df3de0748L, 0x3fe011fab125ff8aL, 0x3fe35dce5f9f2af8L,
        0x3fe02552a5a5d0feL, 0x3fe3521cfb2b78c1L, 0x3fe0389eefce633bL, 0x3fe34679ace01346L,
        0x3fe04bdf9da926d2L, 0x3fe33ae45b57bcb2L, 0x3fe05f14bd26459cL, 0x3fe32f5ced6a1dfaL,
        0x3fe0723e5c1cdf40L, 0x3fe323e34a2b10bfL, 0x3fe0855c884b450eL, 0x3fe3187758e9ebb6L,
        0x3fe0986f4f573520L, 0x3fe30d190130d190L, 0x3fe0ab76bece14d1L, 0x3fe301c82ac40260L,
        0x3fe0be72e4252a82L, 0x3fe2f684bda12f68L, 0x3fe0d163ccb9d6b7L, 0x3fe2eb4ea1fed14bL,
        0x3fe0e44985d1cc8bL, 0x3fe2e025c04b8097L, 0x3fe0f7241c9b497dL, 0x3fe2d50a012d50a0L,
        0x3fe109f39e2d4c96L, 0x3fe2c9fb4d812ca0L, 0x3fe11cb81787ccf8L, 0x3fe2bef98e5a3711L,
        0x3fe12f719593efbcL, 0x3fe2b404ad012b40L, 0x3fe1422025243d44L, 0x3fe2a91c92f3c105L,
        0x3fe154c3d2f4d5e9L, 0x3fe29e4129e4129eL, 0x3fe1675cababa60eL, 0x3fe293725bb804a5L,
        0x3fe179eabbd899a0L, 0x3fe288b01288b013L, 0x3fe18c6e0ff5cf06L, 0x3fe27dfa38a1ce4dL,
        0x3fe19ee6b467c96eL, 0x3fe27350b8812735L, 0x3fe1b154b57da29eL, 0x3fe268b37cd60127L,
        0x3fe1c3b81f713c24L, 0x3fe25e22708092f1L, 0x3fe1d610fe677003L, 0x3fe2539d7e9177b2L,
        0x3fe1e85f5e7040d0L, 0x3fe2492492492492L, 0x3fe1faa34b87094cL, 0x3fe23eb79717605bL,
        0x3fe20cdcd192ab6dL, 0x3fe23456789abcdfL, 0x3fe21f0bfc65beebL, 0x3fe22a0122a0122aL,
        0x3fe23130d7bebf42L, 0x3fe21fb78121fb78L, 0x3fe2434b6f483933L, 0x3fe21579804855e6L,
        0x3fe2555bce98f7cbL, 0x3fe20b470c67c0d9L, 0x3fe26762013430dfL, 0x3fe2012012012012L,
        0x3fe2795e1289b11aL, 0x3fe1f7047dc11f70L, 0x3fe28b500df60782L, 0x3fe1ecf43c7fb84cL,
        0x3fe29d37fec2b08aL, 0x3fe1e2ef3b3fb874L, 0x3fe2af15f02640adL, 0x3fe1d8f5672e4abdL,
        0x3fe2c0e9ed448e8bL, 0x3fe1cf06ada2811dL, 0x3fe2d2b4012edc9dL, 0x3fe1c522fc1ce059L,
        0x3fe2e47436e40268L, 0x3fe1bb4a4046ed29L, 0x3fe2f62a99509546L, 0x3fe1b17c67f2bae3L,
        0x3fe307d7334f10beL, 0x3fe1a7b9611a7b96L, 0x3fe3197a0fa7fe6aL, 0x3fe19e0119e0119eL,
        0x3fe32b1339121d71L, 0x3fe19453808ca29cL, 0x3fe33ca2ba328994L, 0x3fe18ab083902bdbL,
        0x3fe34e289d9ce1d3L, 0x3fe1811811811812L, 0x3fe35fa4edd36ea0L, 0x3fe1778a191bd684L,
        0x3fe37117b54747b5L, 0x3fe16e0689427379L, 0x3fe38280fe58797eL, 0x3fe1648d50fc3201L,
        0x3fe393e0d3562a19L, 0x3fe15b1e5f75270dL, 0x3fe3a5373e7ebdf9L, 0x3fe151b9a3fdd5c9L,
        0x3fe3b68449fffc22L, 0x3fe1485f0e0acd3bL, 0x3fe3c7c7fff73205L, 0x3fe13f0e8d344724L,
        0x3fe3d9026a7156faL, 0x3fe135c81135c811L, 0x3fe3ea33936b2f5bL, 0x3fe12c8b89edc0acL,
        0x3fe3fb5b84d16f42L, 0x3fe12358e75d3033L, 0x3fe40c7a4880dce9L, 0x3fe11a3019a74826L,
        0x3fe41d8fe84672aeL, 0x3fe1111111111111L, 0x3fe42e9c6ddf80bfL, 0x3fe107fbbe011080L,
        0x3fe43f9fe2f9ce67L, 0x3fe0fef010fef011L, 0x3fe4509a5133bb0aL, 0x3fe0f5edfab325a2L,
        0x3fe4618bc21c5ec2L, 0x3fe0ecf56be69c90L, 0x3fe472743f33aaadL, 0x3fe0e40655826011L,
        0x3fe48353d1ea88dfL, 0x3fe0db20a88f4696L, 0x3fe4942a83a2fc07L, 0x3fe0d24456359e3aL,
        0x3fe4a4f85db03ebbL, 0x3fe0c9714fbcda3bL, 0x3fe4b5bd6956e273L, 0x3fe0c0a7868b4171L,
        0x3fe4c679afccee39L, 0x3fe0b7e6ec259dc8L, 0x3fe4d72d3a39fd00L, 0x3fe0af2f722eecb5L,
        0x3fe4e7d811b75bb0L, 0x3fe0a6810a6810a7L, 0x3fe4f87a3f5026e8L, 0x3fe09ddba6af8360L,
        0x3fe50913cc01686bL, 0x3fe0953f39010954L, 0x3fe519a4c0ba3446L, 0x3fe08cabb37565e2L,
        0x3fe52a2d265bc5aaL, 0x3fe0842108421084L, 0x3fe53aad05b99b7cL, 0x3fe07b9f29b8eae2L,
        0x3fe54b2467999497L, 0x3fe073260a47f7c6L, 0x3fe55b9354b40bcdL, 0x3fe06ab59c7912fbL,
        0x3fe56bf9d5b3f399L, 0x3fe0624dd2f1a9fcL, 0x3fe57c57f336f190L, 0x3fe059eea0727586L,
        0x3fe58cadb5cd7989L, 0x3fe05197f7d73404L, 0x3fe59cfb25fae87dL, 0x3fe04949cc1664c5L,
        0x3fe5ad404c359f2cL, 0x3fe0410410410410L, 0x3fe5bd7d30e71c73L, 0x3fe038c6b78247fcL,
        0x3fe5cdb1dc6c1764L, 0x3fe03091b51f5e1aL, 0x3fe5ddde57149923L, 0x3fe02864fc7729e9L,
        0x3fe5ee02a9241675L, 0x3fe0204081020408L, 0x3fe5fe1edad18918L, 0x3fe0182436517a37L,
        0x3fe60e32f44788d8L, 0x3fe0101010101010L, 0x3fe62e42fefa39efL, 0x3fe0000000000000L,
    )

    // ---- the tables of color_lab.cpp's initLabTabs (createLabTabs), built once ----

    private val GAMMA_THRESHOLD = 809.0 / 20000.0
    private val GAMMA_INV_THRESHOLD = 7827.0 / 2500000.0
    private val GAMMA_LOW_SCALE = 323.0 / 25.0
    private val GAMMA_POWER = 12.0 / 5.0
    private val GAMMA_X_SHIFT = 11.0 / 200.0

    private fun applyGamma(x: Float): Float {
        val xd = x.toDouble()
        return (if (xd <= GAMMA_THRESHOLD) xd / GAMMA_LOW_SCALE else pow((xd + GAMMA_X_SHIFT) / (1.0 + GAMMA_X_SHIFT), GAMMA_POWER)).toFloat()
    }

    private fun applyInvGamma(x: Float): Float {
        val xd = x.toDouble()
        return (if (xd <= GAMMA_INV_THRESHOLD) xd * GAMMA_LOW_SCALE else pow(xd, 1.0 / GAMMA_POWER) * (1.0 + GAMMA_X_SHIFT) - GAMMA_X_SHIFT).toFloat()
    }

    /** sRGBGammaTab_b: 8-bit sRGB to linear, times 8. */
    private val gammaTab = IntArray(256) { i -> round((2040f * applyGamma(i.toFloat() / 255f)).toDouble()) }

    /** sRGBInvGammaTab_b: linear (in 1/4096) back to 8-bit sRGB. */
    private val invGammaTab = IntArray(1 shl INV_GAMMA_SHIFT) { i -> round((255f * applyInvGamma((1f / 4096f) * i)).toDouble()) }

    /** LabCbrtTab_b: the cube root (or its linear part near 0) in 1/32768. mulAdd is fused; its product is exact in a
     *  double and the sum fits a double exactly here, so one rounding to float is the fused one. */
    private val cbrtTab = run {
        val scale = 1f / 2040f
        val thresh = 216f / 24389f
        val lscale = 841f / 108f
        val lbias = 16f / 116f
        IntArray(256 * 3 / 2 * (1 shl GAMMA_SHIFT)) { i ->
            val x = scale * i
            val f = if (x < thresh) (x.toDouble() * lscale + lbias).toFloat() else cbrt(x)
            round((32768f * f).toDouble())
        }
    }

    /** LabToYF_b: for each L, y and f(y) in 1/16384. */
    private val labToYF = IntArray(512).also { t ->
        for (i in 0 until 256) {
            val y: Int
            val ify: Int
            if (i <= 20) {
                y = round(((i * LUT_BASE * 20 * 9).toFloat() / (17 * 29 * 29 * 29).toFloat()).toDouble())
                ify = round((LUT_BASE.toFloat() * (16f / 116f + (i * 5).toFloat() / (3 * 17 * 29).toFloat())).toDouble())
            } else {
                val fy = (i * 100 * LUT_BASE).toFloat() / (255 * 116).toFloat() + (16 * LUT_BASE).toFloat() / 116f
                ify = round(fy.toDouble())
                y = round((fy * fy * fy / (LUT_BASE * LUT_BASE).toFloat()).toDouble())
            }
            t[2 * i] = y
            t[2 * i + 1] = ify
        }
    }

    /** abToXZ_b: f(x) or f(z) in 1/16384 back to x or z, from MIN_AB on. */
    private val abToXZ = IntArray(LUT_BASE * 9 / 4) { k ->
        val i = k + MIN_AB
        if (i <= 3390) i * 108 / 841 - LUT_BASE * 16 / 116 * 108 / 841 else i * i / LUT_BASE * i / LUT_BASE
    }

    /** RGB2Lab_b's coefficients: sRGB to XYZ over the white point, in 1/4096 (rows X, Y, Z; columns R, G, B). */
    private val toLab = IntArray(9) { k -> round(4096.0 * RGB_TO_XYZ[k] / D65[k / 3]) }

    /** Lab2RGBinteger's coefficients: XYZ to sRGB times the white point, in 1/4096 (rows R, G, B; columns X, Y, Z). */
    private val toRgb = IntArray(9) { k -> round(4096.0 * XYZ_TO_RGB[k] * D65[k % 3]) }

    private fun descale(x: Int, n: Int) = (x + (1 shl (n - 1))) shr n

    /** COLOR_RGB2Lab for 8 bits: L, a, b of ARGB pixels (alpha ignored), three bytes each. */
    fun rgbToLab(argb: IntArray): ByteArray {
        val out = ByteArray(argb.size * 3)
        val lscale = (116 * 255 + 50) / 100
        val lshift = -((16 * 255 * (1 shl LAB_SHIFT2) + 50) / 100)
        val c = toLab
        for (p in argb.indices) {
            val r = gammaTab[argb[p] shr 16 and 0xff]
            val g = gammaTab[argb[p] shr 8 and 0xff]
            val b = gammaTab[argb[p] and 0xff]
            val fx = cbrtTab[descale(r * c[0] + g * c[1] + b * c[2], LAB_SHIFT)]
            val fy = cbrtTab[descale(r * c[3] + g * c[4] + b * c[5], LAB_SHIFT)]
            val fz = cbrtTab[descale(r * c[6] + g * c[7] + b * c[8], LAB_SHIFT)]
            out[3 * p] = descale(lscale * fy + lshift, LAB_SHIFT2).coerceIn(0, 255).toByte()
            out[3 * p + 1] = descale(500 * (fx - fy) + 128 * (1 shl LAB_SHIFT2), LAB_SHIFT2).coerceIn(0, 255).toByte()
            out[3 * p + 2] = descale(200 * (fy - fz) + 128 * (1 shl LAB_SHIFT2), LAB_SHIFT2).coerceIn(0, 255).toByte()
        }
        return out
    }

    /** COLOR_Lab2RGB for 8 bits (Lab2RGBinteger): opaque ARGB pixels from L, a, b bytes. */
    fun labToRgb(lab: ByteArray): IntArray {
        val shift = LAB_SHIFT + (14 - INV_GAMMA_SHIFT)
        val c = toRgb
        return IntArray(lab.size / 3) { p ->
            val ll = lab[3 * p].toInt() and 0xff
            val aa = lab[3 * p + 1].toInt() and 0xff
            val bb = lab[3 * p + 2].toInt() and 0xff
            val y = labToYF[2 * ll]
            val ify = labToYF[2 * ll + 1]
            val adiv = ((5 * aa * 53687 + (1 shl 7)) shr 13) - 128 * LUT_BASE / 500
            val bdiv = ((bb * 41943 + (1 shl 4)) shr 9) - 128 * LUT_BASE / 200 + 1
            val x = abToXZ[ify + adiv - MIN_AB]
            val z = abToXZ[ify - bdiv - MIN_AB]
            fun out(k: Int) = invGammaTab[descale(c[3 * k] * x + c[3 * k + 1] * y + c[3 * k + 2] * z, shift).coerceIn(0, (1 shl INV_GAMMA_SHIFT) - 1)]
            (0xff shl 24) or (out(0) shl 16) or (out(1) shl 8) or out(2)
        }
    }

    /** OpenCV's CLAHE(clipLimit 2.0, 8 x 8 tiles) of 8-bit pixels (w x h), as clahe.cpp's CPU path. */
    fun clahe(src: ByteArray, w: Int, h: Int): ByteArray {
        val tiles = 8
        // A size that is not a multiple of 8 is padded at the right and the bottom, reflect-101, for the tables only.
        val ew = if (w % tiles == 0) w else w + tiles - w % tiles
        val eh = if (h % tiles == 0) h else h + tiles - h % tiles
        fun reflect(i: Int, n: Int): Int { // borderInterpolate(BORDER_REFLECT_101)
            if (n == 1) return 0
            var p = i
            while (p < 0 || p >= n) p = if (p < 0) -p else 2 * n - 2 - p
            return p
        }
        fun at(x: Int, y: Int) = src[reflect(y, h) * w + reflect(x, w)].toInt() and 0xff
        val tw = ew / tiles
        val th = eh / tiles
        val area = tw * th
        val lutScale = 255f / area
        val clip = maxOf((2.0 * area / 256).toInt(), 1)
        val lut = Array(tiles * tiles) { k ->
            val ty = k / tiles
            val tx = k % tiles
            val hist = IntArray(256)
            for (y in ty * th until (ty + 1) * th) for (x in tx * tw until (tx + 1) * tw) hist[at(x, y)]++
            var clipped = 0
            for (i in 0 until 256) if (hist[i] > clip) { clipped += hist[i] - clip; hist[i] = clip }
            val batch = clipped / 256
            var residual = clipped - batch * 256
            for (i in 0 until 256) hist[i] += batch
            if (residual != 0) {
                val step = maxOf(256 / residual, 1)
                var i = 0
                while (i < 256 && residual > 0) { hist[i]++; i += step; residual-- }
            }
            var sum = 0
            IntArray(256) { i -> sum += hist[i]; round((sum * lutScale).toDouble()).coerceIn(0, 255) }
        }
        val invW = 1f / tw
        val invH = 1f / th
        val out = ByteArray(w * h)
        val x1 = IntArray(w)
        val x2 = IntArray(w)
        val xa = FloatArray(w)
        val xa1 = FloatArray(w)
        for (x in 0 until w) {
            val txf = x * invW - 0.5f
            val t1 = floor(txf).toInt()
            xa[x] = txf - t1
            xa1[x] = 1f - xa[x]
            x1[x] = maxOf(t1, 0)
            x2[x] = minOf(t1 + 1, tiles - 1)
        }
        for (y in 0 until h) {
            val tyf = y * invH - 0.5f
            val t1 = floor(tyf).toInt()
            val ya = tyf - t1
            val ya1 = 1f - ya
            val p1 = maxOf(t1, 0) * tiles
            val p2 = minOf(t1 + 1, tiles - 1) * tiles
            for (x in 0 until w) {
                val v = src[y * w + x].toInt() and 0xff
                val res = (lut[p1 + x1[x]][v] * xa1[x] + lut[p1 + x2[x]][v] * xa[x]) * ya1 +
                    (lut[p2 + x1[x]][v] * xa1[x] + lut[p2 + x2[x]][v] * xa[x]) * ya
                out[y * w + x] = round(res.toDouble()).coerceIn(0, 255).toByte()
            }
        }
        return out
    }

    /** The gamma table of brighten() for a mean lightness [mean] under 110 (unchanged from Trial.kt). */
    fun gammaLut(mean: Double): ByteArray {
        val g = (ln(110 / 255.0) / ln(mean / 255.0)).coerceIn(0.4, 1.0)
        return ByteArray(256) { i -> (255 * Math.pow(i / 255.0, g)).toInt().coerceIn(0, 255).toByte() }
    }

    /** Trial.kt brighten(): CLAHE on the lightness, then the gamma table when the mean lightness is under 110. */
    fun brighten(argb: IntArray, w: Int, h: Int): IntArray {
        val lab = rgbToLab(argb)
        val light = clahe(ByteArray(w * h) { lab[3 * it] }, w, h)
        val mean = (light.sumOf { (it.toInt() and 0xff).toLong() } * (1.0 / light.size)).coerceIn(1.0, 254.0) // cv::mean: sum times 1/n
        val lut = if (mean < 110) gammaLut(mean) else null
        for (p in light.indices) lab[3 * p] = lut?.get(light[p].toInt() and 0xff) ?: light[p]
        return labToRgb(lab)
    }
}
