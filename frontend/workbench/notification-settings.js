(() => {
  'use strict';
  const main = document.getElementById('body');
  if (!main) return;
  const d = window.BPDisplay, tr = d.tr;
  const names = {dingtalk: tr('钉钉','DingTalk'), feishu: tr('飞书','Feishu'), wecom: tr('企业微信','WeCom')};
  const hints = {dingtalk:'oapi.dingtalk.com/robot/send',feishu:'open.feishu.cn/open-apis/bot/v2/hook',wecom:'qyapi.weixin.qq.com/cgi-bin/webhook/send'};
  const states = {
    queued:tr('排队','Queued'),sending:tr('发送中','Sending'),accepted:tr('平台已确认接收','Provider accepted'),
    rejected:tr('平台拒绝','Rejected'),blocked:tr('安全门禁阻止','Blocked'),uncertain:tr('结果不确定，不自动重发','Uncertain; no automatic retry'),
    expired:tr('已过期','Expired'),canceled:tr('已取消','Canceled'),queue_full:tr('队列已满，未发送','Queue full; not sent')
  };
  const events = {market_threshold:tr('行情阈值','Market threshold'),test:tr('通道测试','Channel test'),research_completed:tr('投研完成','Research completed')};
  const errors = {
    IM_VAULT_LOCKED:tr('本机加密库未解锁，不能保存或发送。','Unlock the local vault before saving or sending.'),
    IM_DELIVERY_DISABLED:tr('部署端尚未授权外发。','Outbound delivery is disabled by deployment policy.'),
    IM_CONFIGURATION_CHANGED:tr('配置已变更，请刷新后再试。','Configuration changed. Refresh and try again.'),
    IM_TEST_REQUIRED:tr('请先完成当前配置的通道测试。','Test the current configuration first.'),
    IM_TEST_RATE_LIMIT:tr('同一通道 30 秒内只能提交一次测试。','Only one test per channel every 30 seconds.'),
    IM_QUEUE_FULL:tr('消息队列已满，未发送。','Queue full. Nothing was sent.'),
    IM_INVALID:tr('地址、签名或请求格式不符，请核对。','Invalid endpoint, signature or request format.')
  };
/* Vendored third-party brand identifiers. Only compatibility labels, not affiliation or endorsement.
 * SVG geometry is unchanged; wrapping, sizes, monochrome currentColor and accessibility attributes adapted.
 * Provenance and exact license texts below (included in distributed workbench JS).
 * ant-design/ant-design-icons @ 7f2516ac91226d2b41f93b35cb5197c8d94f7189 :: packages/icons-svg/svg/outlined/dingding.svg
 * SVG blob 78a674124dd3e2c58896174a0e60a810052041be; LICENSE blob dfe5c2183e82554ef991024afb81baac82c7e10a
 * https://github.com/ant-design/ant-design-icons/blob/7f2516ac91226d2b41f93b35cb5197c8d94f7189/packages/icons-svg/svg/outlined/dingding.svg
 * Tencent/tdesign-icons @ 86810427bccda4a287df457f10729f0df0f6b1fb :: svg/logo-wecom.svg
 * SVG blob c8bc19864f63ff92b5899a799a6f245d2c009100; LICENSE blob 789cbde93f8c4f2910c998fb926cc93c97ceeabf
 * https://github.com/Tencent/tdesign-icons/blob/86810427bccda4a287df457f10729f0df0f6b1fb/svg/logo-wecom.svg
 * bytedance/IconPark @ 994225c538b1a42b553bd79be707500e3979ca43 :: source/Brand/new-lark.svg
 * SVG blob e2cf89cb77d7f0a540319137ac933385e65d9c9f; LICENSE blob a77b915b0dba6e5210f977262522e8736a054487
 * https://github.com/bytedance/IconPark/blob/994225c538b1a42b553bd79be707500e3979ca43/source/Brand/new-lark.svg
 * IconPark v1.4.2 metadata packages/svg/icons.json blob 4eced1b0940990ba95ba4943434fcedddc9a336d: new-lark / 飞书-新.
 * All trademarks remain property of their respective holders.
 *
=== ant-design/ant-design-icons ===
MIT LICENSE

Copyright (c) 2018-present Ant UED, https://xtech.antfin.com/

Permission is hereby granted, free of charge, to any person obtaining
a copy of this software and associated documentation files (the
"Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish,
distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to
the following conditions:

The above copyright notice and this permission notice shall be
included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND
NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE
LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION
OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION
WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

=== Tencent/tdesign-icons ===
MIT License

Copyright (c) 2021-present TDesign

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

=== bytedance/IconPark ===
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION

   1. Definitions.

      "License" shall mean the terms and conditions for use, reproduction,
      and distribution as defined by Sections 1 through 9 of this document.

      "Licensor" shall mean the copyright owner or entity authorized by
      the copyright owner that is granting the License.

      "Legal Entity" shall mean the union of the acting entity and all
      other entities that control, are controlled by, or are under common
      control with that entity. For the purposes of this definition,
      "control" means (i) the power, direct or indirect, to cause the
      direction or management of such entity, whether by contract or
      otherwise, or (ii) ownership of fifty percent (50%) or more of the
      outstanding shares, or (iii) beneficial ownership of such entity.

      "You" (or "Your") shall mean an individual or Legal Entity
      exercising permissions granted by this License.

      "Source" form shall mean the preferred form for making modifications,
      including but not limited to software source code, documentation
      source, and configuration files.

      "Object" form shall mean any form resulting from mechanical
      transformation or translation of a Source form, including but
      not limited to compiled object code, generated documentation,
      and conversions to other media types.

      "Work" shall mean the work of authorship, whether in Source or
      Object form, made available under the License, as indicated by a
      copyright notice that is included in or attached to the work
      (an example is provided in the Appendix below).

      "Derivative Works" shall mean any work, whether in Source or Object
      form, that is based on (or derived from) the Work and for which the
      editorial revisions, annotations, elaborations, or other modifications
      represent, as a whole, an original work of authorship. For the purposes
      of this License, Derivative Works shall not include works that remain
      separable from, or merely link (or bind by name) to the interfaces of,
      the Work and Derivative Works thereof.

      "Contribution" shall mean any work of authorship, including
      the original version of the Work and any modifications or additions
      to that Work or Derivative Works thereof, that is intentionally
      submitted to Licensor for inclusion in the Work by the copyright owner
      or by an individual or Legal Entity authorized to submit on behalf of
      the copyright owner. For the purposes of this definition, "submitted"
      means any form of electronic, verbal, or written communication sent
      to the Licensor or its representatives, including but not limited to
      communication on electronic mailing lists, source code control systems,
      and issue tracking systems that are managed by, or on behalf of, the
      Licensor for the purpose of discussing and improving the Work, but
      excluding communication that is conspicuously marked or otherwise
      designated in writing by the copyright owner as "Not a Contribution."

      "Contributor" shall mean Licensor and any individual or Legal Entity
      on behalf of whom a Contribution has been received by Licensor and
      subsequently incorporated within the Work.

   2. Grant of Copyright License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      copyright license to reproduce, prepare Derivative Works of,
      publicly display, publicly perform, sublicense, and distribute the
      Work and such Derivative Works in Source or Object form.

   3. Grant of Patent License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      (except as stated in this section) patent license to make, have made,
      use, offer to sell, sell, import, and otherwise transfer the Work,
      where such license applies only to those patent claims licensable
      by such Contributor that are necessarily infringed by their
      Contribution(s) alone or by combination of their Contribution(s)
      with the Work to which such Contribution(s) was submitted. If You
      institute patent litigation against any entity (including a
      cross-claim or counterclaim in a lawsuit) alleging that the Work
      or a Contribution incorporated within the Work constitutes direct
      or contributory patent infringement, then any patent licenses
      granted to You under this License for that Work shall terminate
      as of the date such litigation is filed.

   4. Redistribution. You may reproduce and distribute copies of the
      Work or Derivative Works thereof in any medium, with or without
      modifications, and in Source or Object form, provided that You
      meet the following conditions:

      (a) You must give any other recipients of the Work or
          Derivative Works a copy of this License; and

      (b) You must cause any modified files to carry prominent notices
          stating that You changed the files; and

      (c) You must retain, in the Source form of any Derivative Works
          that You distribute, all copyright, patent, trademark, and
          attribution notices from the Source form of the Work,
          excluding those notices that do not pertain to any part of
          the Derivative Works; and

      (d) If the Work includes a "NOTICE" text file as part of its
          distribution, then any Derivative Works that You distribute must
          include a readable copy of the attribution notices contained
          within such NOTICE file, excluding those notices that do not
          pertain to any part of the Derivative Works, in at least one
          of the following places: within a NOTICE text file distributed
          as part of the Derivative Works; within the Source form or
          documentation, if provided along with the Derivative Works; or,
          within a display generated by the Derivative Works, if and
          wherever such third-party notices normally appear. The contents
          of the NOTICE file are for informational purposes only and
          do not modify the License. You may add Your own attribution
          notices within Derivative Works that You distribute, alongside
          or as an addendum to the NOTICE text from the Work, provided
          that such additional attribution notices cannot be construed
          as modifying the License.

      You may add Your own copyright statement to Your modifications and
      may provide additional or different license terms and conditions
      for use, reproduction, or distribution of Your modifications, or
      for any such Derivative Works as a whole, provided Your use,
      reproduction, and distribution of the Work otherwise complies with
      the conditions stated in this License.

   5. Submission of Contributions. Unless You explicitly state otherwise,
      any Contribution intentionally submitted for inclusion in the Work
      by You to the Licensor shall be under the terms and conditions of
      this License, without any additional terms or conditions.
      Notwithstanding the above, nothing herein shall supersede or modify
      the terms of any separate license agreement you may have executed
      with Licensor regarding such Contributions.

   6. Trademarks. This License does not grant permission to use the trade
      names, trademarks, service marks, or product names of the Licensor,
      except as required for reasonable and customary use in describing the
      origin of the Work and reproducing the content of the NOTICE file.

   7. Disclaimer of Warranty. Unless required by applicable law or
      agreed to in writing, Licensor provides the Work (and each
      Contributor provides its Contributions) on an "AS IS" BASIS,
      WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
      implied, including, without limitation, any warranties or conditions
      of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A
      PARTICULAR PURPOSE. You are solely responsible for determining the
      appropriateness of using or redistributing the Work and assume any
      risks associated with Your exercise of permissions under this License.

   8. Limitation of Liability. In no event and under no legal theory,
      whether in tort (including negligence), contract, or otherwise,
      unless required by applicable law (such as deliberate and grossly
      negligent acts) or agreed to in writing, shall any Contributor be
      liable to You for damages, including any direct, indirect, special,
      incidental, or consequential damages of any character arising as a
      result of this License or out of the use or inability to use the
      Work (including but not limited to damages for loss of goodwill,
      work stoppage, computer failure or malfunction, or any and all
      other commercial damages or losses), even if such Contributor
      has been advised of the possibility of such damages.

   9. Accepting Warranty or Additional Liability. While redistributing
      the Work or Derivative Works thereof, You may choose to offer,
      and charge a fee for, acceptance of support, warranty, indemnity,
      or other liability obligations and/or rights consistent with this
      License. However, in accepting such obligations, You may act only
      on Your own behalf and on Your sole responsibility, not on behalf
      of any other Contributor, and only if You agree to indemnify,
      defend, and hold each Contributor harmless for any liability
      incurred by, or claims asserted against, such Contributor by reason
      of your accepting any such warranty or additional liability.

   END OF TERMS AND CONDITIONS

   APPENDIX: How to apply the Apache License to your work.

      To apply the Apache License to your work, attach the following
      boilerplate notice, with the fields enclosed by brackets "[]"
      replaced with your own identifying information. (Don't include
      the brackets!)  The text should be enclosed in the appropriate
      comment syntax for the file format. We also recommend that a
      file or class name and description of purpose be included on the
      same "printed page" as the copyright notice for easier
      identification within third-party archives.

   Copyright 2019-present Bytedance Inc.

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.

 */
  const brandMarks=Object.freeze({"dingtalk":"<svg viewBox=\"0 0 1024 1024\" width=\"20\" height=\"20\" aria-hidden=\"true\" focusable=\"false\" fill=\"currentColor\"><path d=\"M573.7 252.5C422.5 197.4 201.3 96.7 201.3 96.7c-15.7-4.1-17.9 11.1-17.9 11.1-5 61.1 33.6 160.5 53.6 182.8 19.9 22.3 319.1 113.7 319.1 113.7S326 357.9 270.5 341.9c-55.6-16-37.9 17.8-37.9 17.8 11.4 61.7 64.9 131.8 107.2 138.4 42.2 6.6 220.1 4 220.1 4s-35.5 4.1-93.2 11.9c-42.7 5.8-97 12.5-111.1 17.8-33.1 12.5 24 62.6 24 62.6 84.7 76.8 129.7 50.5 129.7 50.5 33.3-10.7 61.4-18.5 85.2-24.2L565 743.1h84.6L603 928l205.3-271.9H700.8l22.3-38.7c.3.5.4.8.4.8S799.8 496.1 829 433.8l.6-1h-.1c5-10.8 8.6-19.7 10-25.8 17-71.3-114.5-99.4-265.8-154.5z\"/></svg>","feishu":"<svg viewBox=\"0 0 48 48\" width=\"20\" height=\"20\" aria-hidden=\"true\" focusable=\"false\" fill=\"none\"><path d=\"M17 29C21 29 25 26.9339 28 23.4065C36 14 41.4242 16.8166 44 17.9998C38.5 20.9998 40.5 29.6233 33 35.9998C28.382 39.9259 23.4945 41.014 19 41C12.5231 40.9799 6.86226 37.7637 4 35.4063V16.9998\" stroke=\"currentColor\" stroke-width=\"4\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><path d=\"M5.64808 15.8669C5.02231 14.9567 3.77715 14.7261 2.86694 15.3519C1.95673 15.9777 1.72615 17.2228 2.35192 18.1331L5.64808 15.8669ZM36.0021 35.7309C36.958 35.1774 37.2843 33.9539 36.7309 32.9979C36.1774 32.042 34.9539 31.7157 33.9979 32.2691L36.0021 35.7309ZM2.35192 18.1331C5.2435 22.339 10.7992 28.144 16.8865 32.2239C19.9345 34.2667 23.217 35.946 26.449 36.7324C29.6946 37.522 33.0451 37.4428 36.0021 35.7309L33.9979 32.2691C32.2049 33.3072 29.9929 33.478 27.3947 32.8458C24.783 32.2103 21.9405 30.7958 19.1135 28.9011C13.4508 25.106 8.2565 19.661 5.64808 15.8669L2.35192 18.1331Z\" fill=\"currentColor\"/><path d=\"M33.5947 17C32.84 14.7027 30.8551 9.94054 27.5947 7H11.5947C15.2174 10.6757 23.0002 16 27.0002 24\" stroke=\"currentColor\" stroke-width=\"4\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg>","wecom":"<svg viewBox=\"0 0 24 24\" width=\"20\" height=\"20\" aria-hidden=\"true\" focusable=\"false\" fill=\"currentColor\"><path d=\"M17.3261 8.15754L17.3228 8.15069C17.0394 7.56412 16.6404 6.99422 16.1445 6.47713C14.8786 5.17033 13.0776 4.28741 11.0431 4.05986C10.673 4.01979 10.3047 4 9.94957 4C9.62263 4 9.27922 4.0193 8.91865 4.05952L8.91755 4.05965C6.85659 4.28839 5.03568 5.1673 3.77824 6.46538C3.27725 6.98775 2.87802 7.54898 2.58414 8.14712C2.19144 8.95433 2 9.79185 2 10.6574C2 11.7632 2.33191 12.875 2.98788 13.8581L2.99438 13.8678L2.99435 13.8679C3.38549 14.4616 4.08579 15.2583 4.63143 15.6982L5.61433 16.4906L5.40578 17.366L5.93277 17.0993L6.64094 16.7409L7.40215 16.9656C7.86891 17.1034 8.35651 17.1927 8.91862 17.2554L8.9244 17.256C9.26741 17.2953 9.60902 17.3149 9.94957 17.3149C10.3047 17.3149 10.6736 17.295 11.0448 17.2549C11.5031 17.2043 11.955 17.1167 12.3913 16.9973C12.4856 17.6972 12.8215 18.3342 13.3232 18.8066V18.8073H13.3231C12.6647 19.0154 11.9712 19.1649 11.2619 19.243C10.8205 19.2908 10.3791 19.3149 9.94957 19.3149C9.53203 19.3149 9.11448 19.2908 8.69693 19.243C8.05271 19.1712 7.44429 19.0634 6.83585 18.8838L3.99654 20.3207C3.99654 20.3207 3.70563 20.4523 3.55512 20.4523C3.13758 20.4523 2.85357 20.1671 2.85357 19.748C2.85357 19.4959 2.92051 19.1503 2.98248 18.9077L3.37618 17.2552C2.64845 16.6686 1.81334 15.7106 1.32422 14.9682C0.453338 13.663 0 12.1662 0 10.6574C0 9.48394 0.262458 8.34638 0.787376 7.2687C1.18106 6.46641 1.70599 5.73599 2.33827 5.0774C3.94881 3.41297 6.21551 2.34726 8.69693 2.07185C9.1264 2.02395 9.54395 2 9.94957 2C10.3791 2 10.8205 2.02395 11.2619 2.07185C13.7314 2.34726 15.9742 3.42495 17.5847 5.08937C18.217 5.74795 18.7419 6.49037 19.1237 7.28066C19.5895 8.22633 19.8926 9.2182 19.8928 10.2591C19.7117 10.1958 19.5219 10.1488 19.325 10.1201C18.8263 10.0474 18.3382 10.1001 17.8928 10.2544C17.8917 9.60962 17.7043 8.92531 17.3295 8.16436L17.3261 8.15754ZM21.4505 15.1352L21.4266 15.1113C21.4207 15.1053 21.4116 15.0992 21.4026 15.0932C21.3937 15.0873 21.3848 15.0813 21.3788 15.0754L21.2835 14.9796C20.6632 14.3569 20.2693 13.5906 20.1144 12.7883C20.1144 12.7626 20.1109 12.7369 20.1077 12.7131C20.1049 12.6925 20.1023 12.6732 20.1023 12.6566L20.0666 12.5129C20.0069 12.2854 19.8877 12.0698 19.7086 11.9022C19.1719 11.3633 18.2891 11.3633 17.7521 11.9022C17.2153 12.441 17.2153 13.3271 17.7521 13.866C17.943 14.0575 18.1697 14.1773 18.4203 14.2372C18.4442 14.2491 18.48 14.2491 18.5037 14.2491C18.5157 14.2491 18.5306 14.2521 18.5455 14.2551C18.5604 14.2581 18.5753 14.2611 18.5873 14.2611C19.4104 14.4168 20.1859 14.8119 20.8181 15.4465C20.8659 15.4945 20.9136 15.5424 20.9494 15.5902C21.0806 15.722 21.2835 15.722 21.4147 15.5902C21.546 15.4585 21.546 15.267 21.4505 15.1352ZM20.4001 19.5059L20.3762 19.5298C20.257 19.6257 20.0661 19.6257 19.9228 19.4938C19.7916 19.3622 19.7916 19.1586 19.9228 19.027C19.9701 18.9915 20.0171 18.9443 20.0643 18.8969L20.0643 18.8969L20.0661 18.8951C20.6983 18.2605 21.092 17.4823 21.2471 16.656C21.2471 16.6441 21.2501 16.6291 21.2531 16.6142L21.2531 16.6141C21.256 16.5992 21.259 16.5842 21.259 16.5721C21.259 16.5482 21.259 16.5123 21.271 16.4884C21.3307 16.2369 21.4499 16.0093 21.6408 15.8178C22.1776 15.2789 23.0606 15.2789 23.5973 15.8178C24.1341 16.3567 24.1341 17.2427 23.5973 17.7816C23.4303 17.9612 23.2155 18.081 22.9889 18.1408L22.8458 18.1768C22.8292 18.1768 22.8099 18.1793 22.7893 18.1821C22.7656 18.1853 22.74 18.1888 22.7145 18.1888C21.9151 18.3444 21.1517 18.7395 20.5313 19.3622L20.4359 19.4581C20.4299 19.464 20.4239 19.4731 20.4179 19.4821L20.4179 19.4821C20.4119 19.491 20.406 19.4999 20.4001 19.5059ZM16.0095 18.452L16.0334 18.4759C16.0394 18.4819 16.0484 18.488 16.0574 18.494L16.0575 18.4941C16.0663 18.5 16.0752 18.5059 16.081 18.5118L16.1765 18.6075C16.7969 19.2303 17.1905 19.9966 17.3457 20.7989C17.3457 20.8246 17.3491 20.8503 17.3522 20.8741L17.3523 20.8742C17.355 20.8948 17.3575 20.9141 17.3575 20.9307L17.3935 21.0743C17.453 21.3018 17.5723 21.5174 17.7514 21.685C18.2882 22.2239 19.171 22.2239 19.7078 21.685C20.2447 21.1461 20.2447 20.2601 19.7078 19.7212C19.517 19.5296 19.2903 19.4099 19.0397 19.35C19.0158 19.3381 18.9801 19.3381 18.9562 19.3381C18.9443 19.3381 18.9295 19.3351 18.9146 19.3321C18.8997 19.3291 18.8847 19.3261 18.8727 19.3261C18.0496 19.1705 17.2741 18.7753 16.6419 18.1407C16.5941 18.0927 16.5464 18.0448 16.5107 17.997C16.3794 17.8653 16.1765 17.8653 16.0453 17.997C15.9022 18.1286 15.9022 18.3322 16.0095 18.452ZM17.0476 14.0936L17.0715 14.0696C17.2027 13.9619 17.3936 13.9619 17.5248 14.1055C17.6561 14.2373 17.6561 14.4408 17.5248 14.5725C17.4777 14.608 17.4307 14.6551 17.3835 14.7023L17.3816 14.7043C16.7493 15.3389 16.3557 16.1172 16.2005 16.9435C16.2005 16.9554 16.1976 16.9704 16.1946 16.9854C16.1916 17.0003 16.1887 17.0153 16.1887 17.0272C16.1887 17.0513 16.1887 17.0872 16.1768 17.1111C16.1171 17.3626 15.9978 17.59 15.8069 17.7817C15.2701 18.3206 14.3872 18.3206 13.8504 17.7817C13.3135 17.2428 13.3135 16.3567 13.8504 15.8179C14.0174 15.6383 14.2321 15.5185 14.4588 15.4587L14.602 15.4227C14.6186 15.4227 14.6378 15.4201 14.6583 15.4174L14.6583 15.4174H14.6584C14.6821 15.4142 14.7076 15.4107 14.7332 15.4107C15.5325 15.2551 16.296 14.86 16.9163 14.2373L17.0118 14.1415C17.0179 14.1354 17.0239 14.1263 17.0299 14.1173C17.0358 14.1084 17.0417 14.0995 17.0476 14.0936Z\"/></svg>"});
  const refreshers=new WeakMap();
  function mount(root) {
    root.dataset.imMounted = 'true';
    root.classList.add('bp-live-pref');
    const cards = Object.keys(names).map(key => '<article class="bp-im-card" data-im-channel="'+key+'"><header><h3><span class="bp-im-mark" aria-hidden="true">'+brandMarks[key]+'</span>'+names[key]+'</h3><span class="bp-pref-tag" data-im-state></span></header>'+
      '<p>'+hints[key]+'</p><details><summary>'+tr('配置或更换机器人','Configure or replace bot')+'</summary>'+
      '<form autocomplete="off"><div class="bp-pref-fields"><label>'+tr('Webhook 地址','Webhook URL')+
      '<input type="password" name="url" required maxlength="512" autocomplete="new-password" spellcheck="false"></label>'+
      (key==='wecom'?'':'<label>'+tr('签名密钥（可选）','Signature secret (optional)')+
      '<input type="password" name="secret" maxlength="256" autocomplete="new-password" spellcheck="false"></label>')+
      '</div><button type="submit">'+tr('加密保存（默认关闭）','Save encrypted (disabled)')+'</button></form></details>'+
      '<div class="bp-pref-actions" data-im-actions><button type="button" data-action="test" disabled>'+tr('测试通道','Test')+'</button>'+
      '<button type="button" data-action="enable" hidden>'+tr('订阅投研完成','Subscribe to research completion')+'</button>'+
      '<button type="button" data-action="disable" hidden>'+tr('停止提醒','Stop')+'</button>'+
      '<button type="button" data-action="delete" hidden>'+tr('删除配置','Delete')+'</button></div><p class="bp-im-test-hint" data-im-test-hint></p></article>').join('');
    root.innerHTML='<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+tr('消息提醒','Notifications')+
      '</h2><p>'+tr('三种群机器人可分别订阅。投研完成只发送固定提示，不发送报告、问题、账户或资产。自选阈值规则在行情提醒标签配置。','Subscribe channels separately. Completion alerts contain no report, question, account or holdings. Configure watchlist threshold rules in Market alerts.')+
      '</p></div><button type="button" data-im-refresh>'+tr('刷新','Refresh')+'</button></div>'+
      '<p class="bp-im-policy" data-im-policy></p><div class="bp-im-grid">'+cards+'</div></section>'+
      '<section class="bp-pref-panel bp-im-history"><div class="bp-pref-heading"><h2>'+tr('最近发送状态','Recent delivery status')+'</h2></div>'+
      '<p data-im-history-note class="bp-im-history-note" hidden>'+tr('以下为上次确认的记录，请刷新状态。','Last confirmed records. Refresh to check the current state.')+'</p><div data-im-history class="bp-im-list"></div></section>'+
      '<div class="bp-pref-footer"><p>'+tr('平台接收不等同于群内已读。停止或删除仅取消未发送消息，已提交的请求无法撤回。历史最多保留 2,000 条。','Provider acceptance is not a read receipt. Stop or delete cancels unsent records only. History retains up to 2,000 records.')+
      '</p><p role="status" data-im-status></p></div>';
    let snapshot=null,busy=false,fingerprint="",readError=false,loop;
    const q = s=>root.querySelector(s), status=q('[data-im-status]');
    const channelState = key=>snapshot?.channels.find(v=>v.channel===key);
    const announce=(text,bad=false)=>{status.textContent=text;status.dataset.error=String(bad);};
    function controls() {
      q('[data-im-refresh]').disabled=busy;
      root.querySelectorAll('[data-im-channel]').forEach(card=>{
        const s=channelState(card.dataset.imChannel), ready=!!s, vault=snapshot?.vault_state==='ready', allowed=snapshot?.delivery_allowed===true;
        const configured=!!s?.configured, summary=card.querySelector('summary');
        summary.textContent=!ready?tr('配置或更换机器人','Configure or replace bot'):
          configured?tr('更换机器人配置','Replace bot configuration'):tr('配置机器人','Configure bot');
        if(!ready) {
          const label=card.querySelector('[data-im-state]');
          label.textContent=tr('状态待确认','Status unconfirmed');
          label.dataset.on='false';
        }
        card.querySelectorAll('form input,form button').forEach(el=>el.disabled=busy||!ready||!vault);
        const visible = {
          test:true,
          enable:configured&&vault&&allowed&&s.tested&&!s.enabled,
          disable:configured&&(s.enabled||s.market_subscribed),
          delete:configured
        };
        const actions=card.querySelector('[data-im-actions]');
        actions.hidden=!Object.values(visible).some(Boolean);
        for (const btn of actions.querySelectorAll('[data-action]')) {
          btn.hidden=!visible[btn.dataset.action];
          btn.disabled=busy||btn.hidden||(btn.dataset.action==='test'&&!(configured&&vault&&(snapshot?.test_allowed??allowed)));
          if(btn.dataset.action==='test'){
            btn.title=!ready?tr('状态未确认','Status unconfirmed'):!configured?tr('请先保存机器人配置','Configure the bot first'):!vault?tr('本地密钥库不可用','Local vault unavailable'):!(snapshot?.test_allowed??allowed)?tr('部署策略未允许测试','Testing disabled by deployment policy'):'';
            card.querySelector('[data-im-test-hint]').textContent=btn.title;
          }
        }
      });
    }
    function paint(data) {
      snapshot=data;
      q('[data-im-policy]').textContent=(data.vault_state==='ready'?tr('本地加密密钥库已就绪。','Local encrypted vault ready.'):tr('本地密钥库不可用。','Local vault unavailable.'))+' '+
        ((data.test_allowed??data.delivery_allowed)?tr('允许手动发送测试。','Explicit test delivery allowed.'):tr('部署策略关闭测试外发。','Test delivery disabled by deployment policy.'))+' '+
        (data.delivery_allowed?tr('订阅外发可用，需明确授权。','Subscriptions require explicit consent.'):tr('自动订阅外发关闭。','Automatic subscription delivery is off.'));
      root.querySelectorAll('[data-im-channel]').forEach(card=>{
        const s=channelState(card.dataset.imChannel), label=card.querySelector('[data-im-state]');
        label.textContent=!s?.configured?tr('未配置','Not configured'):
          (s.enabled||s.market_subscribed)?(!data.delivery_allowed?tr('订阅保留，外发关闭','Subscribed; outbound off'):
            data.vault_state!=='ready'?tr('订阅保留，凭据不可用','Subscribed; vault unavailable'):
            s.enabled&&s.market_subscribed?tr('已订阅（投研/行情）','Research and market subscribed'):
            s.market_subscribed?tr('已订阅（行情）','Market subscribed'):tr('已订阅（投研完成）','Research subscribed')):
          s.tested?tr('已测试，未订阅','Tested; off'):tr('已加密，待测试','Encrypted; untested');
        label.dataset.on=String(!!(s?.enabled||s?.market_subscribed) && data.delivery_allowed && data.vault_state==='ready');
      });
      q('[data-im-history-note]').hidden=true;
      const list=q('[data-im-history]');list.replaceChildren();
      if(!data.deliveries.length) {const p=document.createElement('p');p.textContent=tr('暂无提醒记录。','No delivery records.');list.append(p);}
      else for(const row of data.deliveries) {
        const item=document.createElement('div');item.className='bp-im-record';
        for(const value of [names[row.channel]||tr('未知渠道','Unknown'), events[row.event]||tr('未知事件','Unknown event'), states[row.state]||tr('状态待确认','Unknown'),d.time(row.updated_at)]) {
          const cell=document.createElement('span');cell.textContent=value;item.append(cell);
        }
        list.append(item);
      }

    }
    async function update(payload) {
      if(busy||!root.isConnected)return;
      busy=true;if(payload)controls();
      try {
        const headers={'X-BP-Local':'1'};
        const opts={headers,credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(payload?25000:10000)};
        if(payload){headers['Content-Type']='application/json';Object.assign(opts,{method:'POST',body:JSON.stringify(payload)});}
        const r=await fetch('/api/v1/notifications',opts), data=await r.json();
        if(!r.ok) throw Error(data.code||'HTTP');
        if(root.isConnected) {
          const key=JSON.stringify(data);
          if(!snapshot||key!==fingerprint||payload){paint(data);fingerprint=key;}
          if(readError){announce('');readError=false;}
          if(payload) {
            const card=root.querySelector('[data-im-channel="'+payload.channel+'"]');
            if(payload.action==='save'&&card) {
              card.querySelector('details').open=false;
              card.querySelector('summary').focus({preventScroll:true});
            }
            document.dispatchEvent(new Event('bp:im-configuration-changed'));
            announce(payload.action==='test'?tr('测试请求已提交；以记录中的平台确认状态为准。','Test queued; check provider acceptance in the history.'):tr('本地配置已更新。','Local configuration updated.'));
          }
        }
      } catch(err) {
        if(root.isConnected) {
          snapshot=null;readError=!payload;
          q('[data-im-history-note]').hidden=!q('[data-im-history]').childElementCount;
          if(payload?.action==='save') {
            const details=root.querySelector('[data-im-channel="'+payload.channel+'"] details');
            if(details)details.open=true;
          }
          announce(errors[err.message]||tr('无法确认状态，请刷新。','Could not confirm status. Refresh to check.'),true);
        }
      } finally {
        busy=false;
        if(root.isConnected) {
          const active=document.activeElement;
          controls();
          if(payload)loop?.schedule();
          if(active?.matches('[data-action]')&&active.hidden)active.closest('[data-im-channel]')?.querySelector('summary')?.focus({preventScroll:true});
        }
      }
    }
    root.addEventListener('submit',e=>{
      const card=e.target.closest('[data-im-channel]');if(!card)return;e.preventDefault();
      const key=card.dataset.imChannel,s=channelState(key);if(!s||busy)return;
      const data=new FormData(e.target);
      const payload={action:'save',channel:key,version:s.version,url:String(data.get('url')||'').trim(),secret:String(data.get('secret')||'')};
      e.target.reset();void update(payload);
    });
    root.addEventListener('click',e=>{
      const b=e.target.closest('button');if(!b||b.disabled||busy)return;
      if(b.hasAttribute('data-im-refresh')){void update();return;}
      const key=b.closest('[data-im-channel]')?.dataset.imChannel,s=channelState(key),action=b.dataset.action;
      if(!s?.configured||!action)return;
      const payload={action,channel:key,version:s.version};
      if(action==='test'){
        if(!window.confirm(tr('将固定测试消息发送到你配置的群机器人，确认继续？','Send a fixed test message to your configured group bot?')))return;
        payload.consent=true;payload.event_id=crypto.randomUUID().replaceAll('-','');
      } else if(action==='enable'){
        if(!window.confirm(tr('允许今后每次完整投研完成向该群发送固定提醒（不包含正文或资产）？','Allow future complete research runs to send a fixed alert to this group (no report or account data)?')))return;
        payload.consent=true;
      } else if(action==='delete'&&!window.confirm(tr('删除本机加密配置并取消排队消息？','Delete encrypted configuration and cancel queued alerts?')))return;
      void update(payload);
    });
    refreshers.set(root,()=>{if(root.isConnected&&!busy)void update();});
    loop=window.BPLocalRead(root,()=>root.querySelector('details[open]')?undefined:update(),()=>snapshot?.deliveries.some(row=>row.state==='queued'||row.state==='sending')?1500:20000);
  }
  const find=()=>main.querySelectorAll('[data-notification-settings]:not([data-im-mounted])').forEach(mount);
  document.addEventListener('bp:market-alerts-changed',()=>main.querySelectorAll('[data-notification-settings]').forEach(root=>refreshers.get(root)?.()));
  new MutationObserver(find).observe(main,{childList:true,subtree:true});find();
})();
