<!DOCTYPE html>
<html lang="en">

<head>
    <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
    <title>Page Not Found | Daz 3D</title>
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <meta name="description" content="Daz 3D, 3D Models, 3D Animation, 3D Software" />
    <meta name="keywords" content="daz, daz3d, poser, 3D Models, 3D Animation, 3D Software" />
    <meta http-equiv="X-UA-Compatible" content="IE=edge" />
    <meta name="robots" content="INDEX,FOLLOW,noai, noimageai" />
    <meta property="og:title" content="Page Not Found | Daz 3D"/>
    <meta property="og:type" content="website"/>
<meta property="og:url" content="https://www.daz3d.com/no-route"/>
    <meta property="og:image" content="https://www.daz3d.com/static/images/logo/share.png"/>
                
        <meta property="og:image:alt" content="Daz 3D"/>
    <meta property="og:description" content="Daz 3D, 3D Models, 3D Animation, 3D Software"/>
    <meta property="og:site_name" content="Daz 3D"/>

    <link rel="icon" href="/static/images/favicon.ico" type="image/x-icon">
    <link rel="shortcut icon" href="/static/images/favicon.ico" type="image/x-icon">

    <script>
  // configure sentryOnLoad before adding the loader script
  window.sentryOnLoad = function () {
    Sentry.init({
      environment: 'production',
      sampleRate: 0.1,
      replaysSessionSampleRate: 0, // this and replaysOnErrorSampleRate must both be set to 0 for manual control
      replaysOnErrorSampleRate: 0.1,
      denyUrls: [
        // block errors from browser extensions
        /extensions\//i,
        /^chrome-extension:\/\//,
      ],
      tracesSampler: (samplingContext) => {
        if (samplingContext.transactionContext.name === 'CriticalTransaction') {
          return 1.0; // always capture critical transactions
        }
        return 0.1; // sample 10% of other transactions
      },
      beforeSend(event) {
        const pageScoped = true;
        if (!pageScoped) return event;

        const currPathname = window.location.pathname;
        const pageWhitelist = [
          '/shop',
          '/subscription/membership'
        ];

        return pageWhitelist.some(pathname => currPathname.startsWith(pathname))
          ? event
          : null;
      },
      beforeSendTransaction(transaction) {
        // drop transactions from bots
        if (transaction.tags && transaction.tags['user-agent'].includes('bot')) {
          return null; // drop this transaction
        }

        return transaction;
      }
    });
  };
</script>

<script src="https://js.sentry-cdn.com/f0d347d3a96fe344657244ea6ea21381.min.js" crossorigin="anonymous"></script>

    <link rel="stylesheet" href="/groups/design-5d5e9cb4211fb77eb82cf8d6fc56cb71.css" about="0">
    <link rel="stylesheet" href="/groups/product_zoom-5de5dd875434871413473d85f684dcfc.css" about="1">

    <script src="/groups/core-6bc7f48c671b44c41ae396c2653e3e8f.js"></script>
    <script src="/groups/zoom-e08bcb0d067e7f60045f40e697bfffbc.js"></script>

    <link rel="preconnect" href="https://challenges.cloudflare.com" />
    <script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async defer></script>

    <style>
        @keyframes spinner {
            0% { transform: translateY(-50%) rotate(0deg); }
            100% { transform: translateY(-50%) rotate(360deg); }
        }

        .spinner::after {
            animation: 1.5s linear infinite spinner;
            animation-play-state: inherit;
            border: solid 3px #cfd0d1;
            border-bottom-color: #1c87c9;
            border-radius: 50%;
            content: "";
            height: 20px;
            width: 20px;
            display: inline-flex;
            flex-direction: column;
            padding-bottom: 5px;
        }
    </style>

    

    

    <link rel="canonical" href="https://www.daz3d.com/dazstatic/slab/getProducts" />

    <script>
        if (!daz) { var daz = {}; }
        daz.api = new DazApi();

        $(function() {
            const navAnimationSpeed = 240;
            const navBreak = window.matchMedia('(max-width: 1298px)');
            const $header = $('div.header');
            const $panel = $header.find('.nav-panel');

            function openDrawer() {
                $header.find('.bar-search').removeClass('open');
                $('body > .wrapper > .main').addClass('unfocus');
                $panel.removeClass('closed');
                $header.find('.menu-toggle').attr('aria-expanded', 'true');

                const scrollDistance = $(window).scrollTop();
                $('body').attr('data-modal', 'true').css('top', scrollDistance * -1);
                $('body').on('click', handleDrawerOffClick);
            }

            function closeDrawer() {
                $('body > .wrapper > .main').removeClass('unfocus');
                $('body').off('click', handleDrawerOffClick);

                const menuIsOpen = !$panel.hasClass('closed');
                $panel.addClass('closed');
                $header.find('.menu-toggle').attr('aria-expanded', 'false');

                if (!menuIsOpen) return;

                const scrollDistance = Math.abs(parseFloat($('body').css('top'))) || 0;
                $('body').removeAttr('data-modal').css('top', 'unset');
                $(window).scrollTop(scrollDistance);

                window.setTimeout(function() {
                    $header.find('.has-sub, .submenu').addClass('closed');
                }, navAnimationSpeed);
            }

            function handleDrawerOffClick(evt) {
                const $clickTarget = $(evt.target);
                if (!$clickTarget.closest('.nav-panel')[0] && !$clickTarget.closest('.menu-toggle')[0]) {
                    closeDrawer();
                }
            }

            $header.find('.menu-toggle').on('click', function(event) {
                event.preventDefault();
                if ($panel.hasClass('closed')) openDrawer();
                else closeDrawer();
            });

            $header.find('.close-panel').on('click', function(event) {
                event.preventDefault();
                closeDrawer();
            });

            $header.find('.has-sub > .top-level-cat').on('click', function(event) {
                if (!navBreak.matches) return;
                if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.which === 2) return;

                event.preventDefault();
                const $item = $(this).closest('.has-sub');
                const $menu = $item.children('.submenu');
                const isClosed = $menu.hasClass('closed');
                const delayOpen = isClosed && $header.find('.submenu:not(.closed)').length > 0;

                $header.find('.has-sub, .submenu').addClass('closed');
                if (!isClosed) return;

                window.setTimeout(function() {
                    $item.removeClass('closed');
                    $menu.removeClass('closed');
                }, delayOpen ? navAnimationSpeed / 2 : 0);
            });

            $header.find('.search-toggle').on('click', function() {
                const $form = $header.find('.bar-search');
                $form.toggleClass('open');
                if ($form.hasClass('open')) $form.find('.nav-search-input').trigger('focus');
            });

            $header.find('.user-actions .daz-toggler').on('click', function() {
                if (!$panel.hasClass('closed')) closeDrawer();
            });

            function updateLoggedInStatus() {
                if (!daz?.api) return;
                daz.api.addCall("User/info", { callbackClass: this, callbackFunc: (callData, data) => {
                    $header.find('.account').toggleClass('valid', data.customerId > 0);
                }, onlyOnce: false });
            }

            let savedView;
            function windowResizeCleanup() {
                const currentView = navBreak.matches ? 'narrow' : 'wide';
                if (savedView && savedView !== currentView) {
                    closeDrawer();
                    $header.find('.bar-search').removeClass('open');
                }
                savedView = currentView;
            }

            windowResizeCleanup();
            $(window).on('resize', windowResizeCleanup);
            updateLoggedInStatus();
        });
    </script>
</head>

<body class="cms-index-index cms-home">
    <div class="wrapper">
        <noscript>
            <div class="global-site-notice noscript">
                <div class="notice-inner">
                    <p>
                        <strong>JavaScript seems to be disabled in your browser.</strong><br />
                        You must have JavaScript enabled in your browser to utilize the functionality of this website.
                    </p>
                </div>
            </div>
        </noscript>

        <div class="page">
            <div class="headerbanner">
                <div></div>
            </div>

            <div class="header">
                <nav class="site-nav" aria-label="Primary">
                    <div class="main-nav">
                        <div class="nav-tools">
                            <button type="button" class="menu-toggle" aria-label="Open menu" aria-expanded="false" aria-controls="site-nav-panel">
                                <img src="/static/images/nav/hamburger.svg" alt="">
                            </button>
                            <button type="button" class="search-toggle" aria-label="Search">
                                <i class="fd fd-mag-thin"></i>
                            </button>
                        </div>

                        <a class="logo-url" href="/">
                            <img class="daz-logo" src="/static/images/daz3d.svg" alt="Daz 3D">
                        </a>

                        <div class="nav-panel closed" id="site-nav-panel">
                            <div class="panel-head">
                                <button type="button" class="close-panel" aria-label="Close menu">
                                    <i class="fd fd-x-thin"></i>
                                </button>
                                <form class="nav-search" action="/catalogsearch/result" method="get">
                                    <input class="nav-search-input" type="text" placeholder="Search Store" name="q" maxlength="128" autocomplete="off">
                                    <button type="submit" class="search-form-submit" aria-label="Search">
                                        <i class="fd fd-mag-thin"></i>
                                    </button>
                                </form>
                            </div>

                            <ul class="primary-nav">
                                <li>
                                    <a href="/shop" class="top-level-cat"><span>Shop</span></a>
                                </li>

                                <li class="has-sub closed">
                                    <a href="/technology/" class="top-level-cat">
                                        <span>3D Software</span>
                                        <i class="fd fd-chevron-right-thin" aria-hidden="true"></i>
                                    </a>
                                    <ul class="submenu closed">
                                        <li><a href="/daz-studio-premier">Daz Studio Premier</a></li>
                                        <li><a href="/technology/">Daz Studio</a></li>
                                        <li><a href="/install-manager-info">Install Manager</a></li>
                                        <li class="nav-item-divider"><span class="divider-label">Exporters</span></li>
                                        <li><a href="/daz-to-roblox">Daz to Roblox</a></li>
                                        <li><a href="/maya-bridge">Daz to Maya</a></li>
                                        <li><a href="/blender-bridge">Daz to Blender</a></li>
                                        <li><a href="/unreal-bridge">Daz to Unreal</a></li>
                                        <li><a href="/unity-bridge">Daz to Unity</a></li>
                                        <li><a href="/3ds-max-bridge">Daz to 3ds Max</a></li>
                                        <li><a href="/cinema-4d-bridge">Daz to Cinema 4D</a></li>
                                    </ul>
                                </li>

                                <li class="has-sub closed">
                                    <a href="/shop" class="top-level-cat">
                                        <span>3D Models</span>
                                        <i class="fd fd-chevron-right-thin" aria-hidden="true"></i>
                                    </a>
                                    <ul class="submenu closed">
                                        <li><a href="/introducing-genesis-9">Genesis 9</a></li>
                                        <li><a href="/genesis-8-1">Genesis 8.1</a></li>
                                        <li><a href="/free-3d-models">Free 3D Models</a></li>
                                        <li><a href="/shop#filter_file_formats=FBX^GLB&filtered=1">Game Ready</a></li>
                                    </ul>
                                </li>

                                <li class="has-sub closed">
                                    <a href="/our-community" class="top-level-cat">
                                        <span>Community</span>
                                        <i class="fd fd-chevron-right-thin" aria-hidden="true"></i>
                                    </a>
                                    <ul class="submenu closed">
                                        <li class="narrow-only"><a href="/our-community">Our Community</a></li>
                                        <li><a href="/gallery/">Gallery</a></li>
                                        <li><a href="/forums/">Forums</a></li>
                                        <li><a href="/blog/">Blog</a></li>
                                        <li><a href="/press-room">Press</a></li>
                                        <li><a href="/help/">Help</a></li>
                                    </ul>
                                </li>

                                <li class="has-sub closed">
                                    <a href="/memberships" class="top-level-cat">
                                        <span>Memberships</span>
                                        <i class="fd fd-chevron-right-thin" aria-hidden="true"></i>
                                    </a>
                                    <ul class="submenu closed">
                                        <li><a href="/daz-premier">Daz Premier</a></li>
                                        <li><a href="/daz-plus">Daz Plus</a></li>
                                        <li><a href="/daz-base">Daz Base</a></li>
                                        <li class="nav-item-divider"></li>
                                        <li><a href="/memberships">Compare</a></li>
                                    </ul>
                                </li>

                                <li class="has-sub closed">
                                    <a href="/ai-solutions" class="top-level-cat">
                                    <span>AI Solutions</span>
                                    <i class="fd fd-chevron-right-thin" aria-hidden="true"></i>
                                    </a>
                                    <ul class="submenu closed">
                                        <li class="nav-item-divider"><span class="divider-label">Creative Tools</span></li>
                                        <li><a href="/ai-scene-enhancer">AI Scene Enhancer</a></li>
                                        <li><a href="/generative-credits">Generative Credits</a></li>
                                        <li class="nav-item-divider" style="margin-top:.5rem"><span class="divider-label">Enterprise Tools</span></li>
                                        
                                        <li><a href="/ai-training-data">Synthetic Training Data</a></li>
                                        <li><a href="/physical-ai">Physical AI</a></li>
                                        
                                    </ul>
                                </li>
                            </ul>
                        </div>

                        <form class="nav-search bar-search" action="/catalogsearch/result" method="get">
                            <input class="nav-search-input" type="text" placeholder="Search Store" name="q" maxlength="128" autocomplete="off">
                            <button type="submit" class="search-form-submit" aria-label="Search">
                                <i class="fd fd-mag-thin"></i>
                            </button>
                        </form>

                        <a class="download-studio" href="/get_studio/">Download Studio <i class="fd fd-arrow-down-thin"></i></a>

                        <ul class="user-actions">
                            <li class="account">
                                <a href="javascript:;" class="daz-toggler" data-toggleelem="#account_drop" data-togglegroup="topbar">
                                    <i class="fd fd-account"></i>
                                </a>
                            </li>
                            <li class="site-notifs" style="display: none;">
                                <a href="javascript:;" class="site-notifs-container daz-toggler" data-toggleelem="#user-notifs-dd" data-togglegroup="topbar">
                                    <i class="fd fd-bell site-notifs-icon"></i>
                                    <span class="site-notifs-cnt badge" style="display: none;"></span>
                                </a>
                            </li>
                            <li class="cart_btn static-placeholder" data-apitemplate="shoppingCartIndicator" data-apicall="Cart/contents">
                                <a href="javascript:" class="js-gotocart cart_btn_content">
                                    <i class="fd fd-cart-empty"></i>
                                </a>
                            </li>
                        </ul>
                    </div>
                </nav>
            </div>

            <div id="user-notifs-dd" style="display: none;" class="dropdown_content bs5-px-4 bs5-pt-2 bs5-pb-3">
                <div class="notifs-msg-container">
                    <div class="notifs-msg-header">
                        <h4 class="site-notifs-section-label">Notifications</h4>
                        <div class="close-dd daztoggle-close">
                            <i class="fd fd-ex-cir"></i>
                        </div>
                    </div>
                    <p class="no-notifs-msg bs5-my-2 bs5-py-1">You currently have no notifications.</p>
                    <div class="notifs-msgs"></div>
                </div>
            </div>

            <div id="account_drop" class="dropdown_content static-placeholder" data-apitemplate="accountDropdownnew"
                data-apicall="User/info" data-turnstile-sitekey="0x4AAAAAAF0424KETDVe8lm0" data-google-client-id="215104622526-8e9gmsuj46968l4o7h9b9pslh3tp9t6a.apps.googleusercontent.com">
                <span class="loading">Loading...</span>
            </div>
            <div id="size_box" style="display: none;"></div>
            <div id="messages" class="static-placeholder" data-apitemplate="messages" data-apicall="Sessions/message">
            </div>
        </div>

        <div style="clear:all;"></div>

        <div class="main col1-layout">
            <div class="col-main">
                <div class="std">
<style>
	#fourohfour {
		background: #fff ;
		background-size: 100%;
		margin: 0;
		padding: 0;	

	}
	
	#figure {
		background: url('/media/404/figure-full.png') no-repeat;
		background-size: auto 100%;
		background-position: left top;
		padding: 10% 0;


	}
	#figure .rightAlign .itemContainer {
		margin-right: 6%;
	}
	
	#figure .rightAlign {
		margin: 0 1% 0 25%;
		padding-top: 1.5%;
	}
	
	#fourohfour p {
		font-size: 12pt;
	}

	.block {
		visibility: hidden;
		display: block;
		width: 100%;
	}

	.logo {
		width: 100%;
		max-width: 600px;
	}

  .redBtn {
		padding: 10px 15px;
		border: 2px solid #00aeef !important;
		background: #00aeef !important;
		color: #fff !important;

	}
	
	.redBtn:hover {
		background: #006d96 !important;

	}

 	.setup1 {
		padding-top: 0;
		padding-bottom: 5%;
	}

@media (max-width: 1152px) and (min-width: 0px) {
	#figure {
		background-position: 20% top;

	}
}

@media (max-width: 1024px) and (min-width: 0px) {

	#figure {
		background: #fff;
		background-size: auto 100%;
	}

	#figure .rightAlign {
	    margin: 0 1% 0 1%;
	    padding-top: 1.5%;
	    text-align: center;
	}
}


</style>

<article id="fourohfour">
	
	<section id="figure" class="setup1">
		<div class="rightAlign">
			<div style="text-align: center;">
				<img class="logo" src="/media/404/logo3.png" alt="oops">
					<p>It looks like you are trying to access a page that doesn’t exist or is no longer active.<br><br>You can check out our shop page to see our daily promotions and offers.</p><br><br>
					<p><a class="button large redBtn" href="/shop">Shop Now</a></p>
			</div>
		</div>
	</section>
</article>
<style>
#adding-to-cart-animation {
  width: 80%;
  bottom: 10vh;
  left: 50%;
  transform: translateX(-50%);
  position: fixed;
  padding: 15px 15px 25px;
  background-color: rgba(34, 42, 48, 0.97);
  border-radius: 4px;
  box-sizing: border-box;
  box-shadow: 0 10px 20px rgba(0, 0, 0, 0.5);
  z-index: 100;
}
@media screen and (min-width: 576px) {
  #adding-to-cart-animation {
    width: 300px;
  }
}
@media screen and (min-width: 768px) {
  #adding-to-cart-animation {
    width: 350px;
  }
}
@media screen and (min-width: 992px) {
  #adding-to-cart-animation {
    width: 375px;
  }
}
@media screen and (min-width: 1200px) {
  #adding-to-cart-animation {
    width: 400px;
  }
}
@media screen and (min-width: 1400px) {
  #adding-to-cart-animation {
    width: 450px;
  }
}
#adding-to-cart-animation h5 {
  color: #e6eaed;
}
#adding-to-cart-animation img.daz-logo {
  height: 30px;
}
#adding-to-cart-animation .progress-bar {
  border-radius: 8px;
  height: 6px;
  background-image: linear-gradient(to right, #8C00FF, #A31AFF);
  animation: loading 2s infinite;
}
@keyframes loading {
  0% {
    width: 0;
  }
  20% {
    width: 15%;
  }
  30% {
    width: 35%;
  }
  60% {
    width: 75%;
  }
  75% {
    width: 100%;
  }
  100% {
    width: 100%;
  }
}
#footer-container {
  background-color: #1A1E21;
  margin: 0;
  padding: 0;
  position: relative;
  color: #EDEAE0;
  z-index: 98;
}
#footer-container p, #footer-container address {
  color: #D6D6D6;
  font-size: 12px;
  font-style: normal;
  font-weight: 400;
}
#footer-container .footer {
  padding: 0;
}
#footer-container .footer ul {
  position: relative;
}
#footer-container .footer li {
  display: inline-block;
  padding: 0;
  vertical-align: top;
}
#footer-container .footer .text-links {
  display: inline-block;
  vertical-align: top;
  margin-right: 10%;
  font-size: 14px;
  font-weight: 500;
  line-height: 34px;
  text-align: left;
}
#footer-container .footer .text-links a {
  text-decoration: none;
  color: #EDEAE0;
  font-size: 14px;
  font-weight: 300;
  padding: 5px;
  line-height: 34px;
  transition: all 0.5s ease-in-out;
}
#footer-container .footer .text-links a:first-of-type {
  padding-left: 0;
}
#footer-container .footer .text-links a:hover, #footer-container .footer .text-links a :focus {
  color: #FBA52C;
  transition: all 0.5s ease-in-out;
}
#footer-container .footer #legal-links a {
  font-style: normal;
  font-weight: 400;
  font-size: 12px;
  line-height: 20px;
  letter-spacing: 0.05em;
  color: #D6D6D6;
  text-decoration: none;
  cursor: pointer;
  transition: all 0.5s ease-in-out;
}
#footer-container .footer #legal-links a:hover, #footer-container .footer #legal-links a :focus {
  color: #FBA52C;
  transition: all 0.5s ease-in-out;
}
#footer-container .footer .social-media-icons {
  width: 100%;
  position: relative;
  z-index: 99;
  padding: 0;
}
@media only screen and (max-width: 801px) {
  #footer-container .footer .social-media-icons {
    float: none;
    margin: 0 auto;
  }
}
#footer-container .footer .social-media-icons li {
  padding-right: 1.95rem;
  transition: all 0.5s ease-in-out;
  cursor: pointer;
}
#footer-container .footer .social-media-icons li svg path {
  fill: #D6D6D6;
  padding-right: 1rem;
}
#footer-container .footer .social-media-icons li:hover svg path {
  fill: #FBA52C;
  transition: all 0.5s ease-in-out;
}
#footer-container .footer .footerMenu {
  padding-top: 4%;
  display: flex;
  flex-wrap: nowrap;
}
#footer-container .footer .copyright {
  text-align: left;
  color: #D6D6D6;
  padding-bottom: 4%;
  font-size: 12px;
}
#footer-container .footer p.dazLogo {
  font-size: 30px;
  color: #B4B5BF;
  font-weight: 600;
}
#footer-container .footer .tafi-logo {
  height: 15px;
  margin-top: -0.5rem;
  width: auto;
}
#footer-container .footer .gray {
  color: #D6D6D6;
}
#footer-container .footer .blueFontup {
  font-style: normal;
  font-weight: 400;
  font-size: 12px;
  line-height: 34px;
  letter-spacing: 0.39em;
  text-transform: uppercase;
  color: #FFFFFF;
  cursor: default;
}
#footer-container .footer .daz-connect {
  font-style: normal;
  margin-top: 1.75rem;
  margin-bottom: 0.5rem;
  font-weight: 400;
  font-size: 12px;
  line-height: 18px;
  letter-spacing: 0.39em;
  text-transform: uppercase;
  color: #FFFFFF;
}
#footer-container .footer .daz-cv {
  cursor: default !important;
}
#footer-container .footer .daz-address {
  line-height: 20px;
  margin-top: 2rem;
  letter-spacing: 0.05em;
}
#footer-container .footer .daz-tafi-tagline {
  font-style: normal;
  font-weight: 400;
  font-size: 12px;
  line-height: 20px;
  letter-spacing: 0.05em;
  margin-top: 1rem;
}
#footer-container .footer .white-bar {
  width: 100%;
  height: 5px;
  background-color: #FFFFFF;
  margin: auto;
  margin-top: 2rem;
  margin-bottom: 3rem;
}
#footer-container .footer .boldMe {
  font-weight: 600;
}
#footer-container .footer .logoMobile {
  display: none;
}
#footer-container .footer .footerMenuMobile {
  display: none;
}
#footer-container .footer .text-linksMobile {
  display: inline-block;
  vertical-align: top;
  margin-right: 10%;
}
#footer-container .footer .text-linksMobile a {
  text-decoration: none;
  color: #EDEAE0;
  font-weight: 300;
}
#footer-container .footer .text-linksMobile:hover, #footer-container .footer .text-linksMobile:focus {
  color: #FBA52C;
}
@media only screen and (max-width: 801px) {
  #footer-container .footer {
    text-align: center;
  }
  #footer-container .footer .logoMobile {
    display: inherit;
    text-align: center;
  }
  #footer-container .footer .footerMenu {
    display: none;
  }
  #footer-container .footer .text-linksMobile {
    display: block;
    vertical-align: top;
    margin-right: 2%;
    text-align: center;
  }
  #footer-container .footer .footerMenuMobile {
    display: block;
    text-align: center;
    margin: auto;
    width: 100%;
    position: relative;
  }
}
</style>

    <div id="adding-to-cart-animation" style="display: none;">
        <div class="bs5-d-flex bs5-justify-content-between bs5-align-items-center bs5-mb-2">
            <h5>Adding to Cart&hellip;</h5>
            <img class="daz-logo bs5-d-none bs5-d-md-inline" src="/static/images/logo/daz-logo-main.png">
        </div>
        <div class="progress-bar"></div>
    </div>

    <section id="footer-container" class="bs5-p-4">
        <div class="bs5-container footer">
            <div class="bs5-row">
                <div class="bs5-col-12 bs5-col-lg-5 bs5-text-start bs5-order-last bs5-order-lg-first daz-cv bs5-mt-5">
                    <div class="bs5-d-block bs5-d-lg-none white-bar"></div>
                    <svg width="168" height="50" viewBox="0 0 168 50" fill="none" xmlns="http://www.w3.org/2000/svg">
                        <path d="M16.4346 0.0704346C24.7637 0.0704346 30.186 1.72811 34.4903 4.62904C40.9187 9.08404 44.8876 16.2846 44.8876 24.3139C44.8876 32.3433 40.9187 39.5438 34.4903 43.9988C30.2419 46.8997 24.7637 48.5574 16.4346 48.5574H0V0.0704346H16.4346ZM30.9686 13.7981C28.0618 10.3791 23.8134 8.41061 17.5526 8.41061H10.1179V40.3208H17.6085C23.8134 40.3208 28.0618 38.3006 31.0245 34.9334C33.4282 32.1361 34.8257 28.4063 34.8257 24.4175C34.7698 20.2733 33.3723 16.5436 30.9686 13.7981Z" fill="white"/>
                        <path d="M84.5211 48.556H75.1858V45.8623C72.1673 48.2452 68.7574 49.2812 65.068 49.2812C59.7016 49.2812 54.6147 47.0537 51.3725 43.583C48.5216 40.5266 46.7328 36.3825 46.7328 31.772C46.7328 21.8778 54.6706 14.2111 64.5649 14.2111C68.7015 14.2111 72.335 15.4543 75.1858 17.63V14.9363H84.5211V48.556ZM74.7945 26.7472C72.7822 24.2607 69.54 22.603 65.7947 22.603C60.0929 22.603 56.4594 26.9544 56.4594 31.8239C56.4594 37.1077 60.596 40.9929 66.0183 40.9929C69.7077 40.9929 72.894 39.3352 74.7945 36.8487V26.7472Z" fill="white"/>
                        <path d="M120.073 20.4766L102.52 40.9385H121.582V48.5534H89.4395V43.0106L106.768 22.5487H90.8929V14.9337H120.073V20.4766Z" fill="white"/>
                        <path d="M127.117 16.8358C128.123 18.338 129.968 19.3223 132.316 19.3223C135.67 19.3223 137.85 16.8876 137.85 14.0384C137.85 11.0339 135.279 8.75459 131.925 8.75459C130.695 8.75459 129.968 8.9618 129.633 9.06541V7.97756L135.558 1.65767H126.67V0H138.521V1.08785L132.819 7.20052C136.844 7.45953 139.806 10.4123 139.806 14.0902C139.806 17.82 136.788 21.0317 132.372 21.0317C129.409 21.0317 127.005 19.8403 125.664 17.7682L127.117 16.8358Z" fill="white"/>
                        <path d="M157.023 18.7524C155.178 19.9957 152.886 20.7209 149.308 20.7209H142.936V0H149.308C152.83 0 155.178 0.725232 157.023 1.96849C159.762 3.88517 161.439 6.94151 161.439 10.3605C161.439 13.7794 159.762 16.8876 157.023 18.7524ZM156.016 3.41895C154.395 2.2793 152.327 1.65767 149.197 1.65767H144.836V19.0115H149.197C152.327 19.0115 154.395 18.4416 156.016 17.2502C158.196 15.6443 159.538 13.106 159.538 10.3087C159.538 7.56314 158.252 5.02483 156.016 3.41895Z" fill="white"/>
                        <path d="M164.289 15.6602C165.798 15.6602 167.084 16.7998 167.084 18.2503C167.084 19.6489 165.854 20.8404 164.289 20.8404C162.78 20.8404 161.494 19.7007 161.494 18.2503C161.494 16.7998 162.724 15.6602 164.289 15.6602ZM164.289 20.426C165.631 20.426 166.693 19.4417 166.693 18.1985C166.693 16.9552 165.631 15.971 164.289 15.971C162.948 15.971 161.886 16.9552 161.886 18.1985C161.886 19.4417 162.948 20.426 164.289 20.426ZM165.072 19.5971L164.066 18.1985H163.674V19.5971H163.283V16.7998H164.345C164.736 16.7998 164.904 16.9034 165.072 17.007C165.239 17.1624 165.295 17.3178 165.295 17.525C165.295 17.7322 165.184 17.8877 165.072 18.0431C164.96 18.1467 164.792 18.1985 164.513 18.2503L165.519 19.6489H165.072V19.5971ZM164.289 17.8877C164.569 17.8877 164.68 17.8359 164.792 17.7322C164.848 17.6804 164.904 17.5768 164.904 17.4732C164.904 17.3696 164.848 17.266 164.792 17.2142C164.736 17.1106 164.625 17.0588 164.289 17.0588H163.618V17.8359H164.289V17.8877Z" fill="white"/>
                    </svg>
                    <p class="gray daz-tafi-tagline">Daz 3D is part of <a href="https://maketafi.com/" target="_blank"><img class="tafi-logo" src="https://cdn.daz3d.com/file/dazcdn/media/shop/sale-promo/home/footer/tafi-no-r-white.png" alt="Tafi"></a></p>
                    <p class="daz-connect">Connect</p>
                    <div class="social-media-icons">
                        <ul class="social-media-icons">
                            <li id="instagram">
                                <a href="https://www.instagram.com/daz3dofficial/" target="_blank">
                                    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">
                                        <path d="M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zm0-2.163c-3.259 0-3.667.014-4.947.072-4.358.2-6.78 2.618-6.98 6.98-.059 1.281-.073 1.689-.073 4.948 0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98 1.281.058 1.689.072 4.948.072 3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98-1.281-.059-1.69-.073-4.949-.073zm0 5.838c-3.403 0-6.162 2.759-6.162 6.162s2.759 6.163 6.162 6.163 6.162-2.759 6.162-6.163c0-3.403-2.759-6.162-6.162-6.162zm0 10.162c-2.209 0-4-1.79-4-4 0-2.209 1.791-4 4-4s4 1.791 4 4c0 2.21-1.791 4-4 4zm6.406-11.845c-.796 0-1.441.645-1.441 1.44s.645 1.44 1.441 1.44c.795 0 1.439-.645 1.439-1.44s-.644-1.44-1.439-1.44z"/>
                                    </svg>
                                </a>
                            </li>
                            <li id="facebook">
                                <a href="https://www.facebook.com/Daz3DOfficial" target="_blank">
                                    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">
                                        <path d="M22.675 0h-21.35c-.732 0-1.325.593-1.325 1.325v21.351c0 .731.593 1.324 1.325 1.324h11.495v-9.294h-3.128v-3.622h3.128v-2.671c0-3.1 1.893-4.788 4.659-4.788 1.325 0 2.463.099 2.795.143v3.24l-1.918.001c-1.504 0-1.795.715-1.795 1.763v2.313h3.587l-.467 3.622h-3.12v9.293h6.116c.73 0 1.323-.593 1.323-1.325v-21.35c0-.732-.593-1.325-1.325-1.325z"/>
                                    </svg>
                                </a>
                            </li>
                            <li id="youtube">
                                <a href="https://www.youtube.com/channel/UC38T95wHAxyCrOO6b1tD7Nw?sub_confirmation=1" target="_blank">
                                    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">
                                        <path d="M19.615 3.184c-3.604-.246-11.631-.245-15.23 0-3.897.266-4.356 2.62-4.385 8.816.029 6.185.484 8.549 4.385 8.816 3.6.245 11.626.246 15.23 0 3.897-.266 4.356-2.62 4.385-8.816-.029-6.185-.484-8.549-4.385-8.816zm-10.615 12.816v-8l8 3.993-8 4.007z"/>
                                    </svg>
                                </a>
                            </li>
                            <li id="twitter">
                                <a href="https://twitter.com/Daz3d" target="_blank">
                                    <svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24">
                                        <path d="M24 4.557c-.883.392-1.832.656-2.828.775 1.017-.609 1.798-1.574 2.165-2.724-.951.564-2.005.974-3.127 1.195-.897-.957-2.178-1.555-3.594-1.555-3.179 0-5.515 2.966-4.797 6.045-4.091-.205-7.719-2.165-10.148-5.144-1.29 2.213-.669 5.108 1.523 6.574-.806-.026-1.566-.247-2.229-.616-.054 2.281 1.581 4.415 3.949 4.89-.693.188-1.452.232-2.224.084.626 1.956 2.444 3.379 4.6 3.419-2.07 1.623-4.678 2.348-7.29 2.04 2.179 1.397 4.768 2.212 7.548 2.212 9.142 0 14.307-7.721 13.995-14.646.962-.695 1.797-1.562 2.457-2.549z"/>
                                    </svg>
                                </a>
                            </li>
                         
                        </ul>
                    </div>
                    <p class="gray daz-address">
                      DAZ Productions, Inc.
                      <br>
                      7533 S Center View Ct #4664
                      <br>
                      West Jordan, UT 84084
                  	</p>
                </div>
                <div class="bs5-col">
                    <div class="bs5-row bs5-pb-0 bs5-pb-lg-5">
                        <div class="bs5-col-12 bs5-col-sm-6 bs5-col-xxl-3 bs5-text-start">
                            <div class="text-links">
                                <p class="blueFontup bs5-mt-5">HELP</p>
                                <p><a href="/help" target="_blank">Contact Us</a></p>
                                <p><a href="/help/help-daz-3d-video-tutorials" target="_blank">Tutorials</a></p>
                                <p><a href="https://helpdaz.zendesk.com/hc/en-us" target="_blank">Help Center</a></p>
                                <p><a href="/pa/landing" target="_blank">Sell Your 3D Content</a></p>
                                <p><a href="/community/community-affiliate-program" target="_blank">Affiliate Program</a></p>
                                <p><a href="http://docs.daz3d.com/doku.php" target="_blank">Documentation Center</a></p>
                                <p><a href="/open-source" target="_blank">Open Source</a></p>
                              	<p><a href="#" class="termly-display-preferences">Consent Preferences</a></p>
                            </div>
                        </div>
                        <div class="bs5-col-12 bs5-col-sm-6 bs5-col-xxl-3 bs5-text-start">
                            <div class="text-links">
                                <p class="blueFontup bs5-mt-5">JOIN DAZ</p>
                              	<p><a href="/memberships" target="_blank">Memberships</a></p>
                                <p><a href="https://blog.daz3d.com/" target="_blank">Blog</a></p>
                                <p><a href="/about-us" target="_blank">About Us</a></p>
                                <p><a href="/press-room" target="_blank">Press</a></p>
                                <p><a href="/about-us#careers" target="_blank">Careers</a></p>
                                <p><a href="/daz-bridges/">Bridges</a></p>
                                <!--<p><a href="/daz-3d-enterprise" target="_blank">Enterprise Licenses</a></p>-->
                            </div>
                        </div>
                        <div class="bs5-col-12 bs5-col-sm-6 bs5-col-xxl-3 bs5-text-start">
                            <div class="text-links">
                                <p class="blueFontup bs5-mt-5">Community</p>
                                <p><a href="/in-the-studio-with-daz-3d">In the Studio</a></p>
                                <p><a href="/gallery">Gallery</a></p>
                                <p><a href="/forums">Forum</a></p>
                            </div>
                        </div>
                        <div class="bs5-col-12 bs5-col-sm-6 bs5-col-xxl-3 bs5-text-start">
                            <div class="text-links">
                                <p class="blueFontup bs5-mt-5">DAZ STORE</p>
                                <p><a href="/shop">Shop</a></p>
                                <p><a href="/free-3d-models">Freebies</a></p>
                                <p><a href="/vendor">Published Artists</a></p>
                            </div>
                        </div>
                    </div>
                </div>
            </div>
            <div class="bs5-row">
                <div class="bs5-col-12 bs5-col-lg-5"><span></span></div>
                <div class="bs5-col">
                    <p class="bs5-text-start" id="legal-links"><a href="/daz-licenses">Licensing Agreement</a> | <a href="/terms-of-service">Terms of Service</a> | <a href="/privacy-policy">Privacy Policy</a> | <a href="/eula">EULA</a></p>
                    <address class="copyright">© 2026 Daz Productions Inc. All Rights Reserved.</address>
                </div>
            </div>
        </div>
    </section>
</div>

<script type="text/javascript">
// check if already added
if(!$('script[src*="/dazstatic/slab/getPrices/"]').length) {
    (function () {
        var v = "; " + document.cookie; var p = v.split("; customergroup=");
        var _cg = 0; if (p.length == 2) _cg = p.pop().split(";").shift();
        var gp = document.createElement('script'); gp.type = 'text/javascript'; gp.async = true;
        gp.src = "/dazstatic/slab/getPrices/id/" + _cg;
        var s = document.getElementsByTagName('script')[0]; s.parentNode.insertBefore(gp, s);
    })();
}
</script>
    <script type="text/javascript">
        if (!daz) { var daz = {}; };
            daz.config = {"url":"https://www.daz3d.com/","secure_url":"https://www.daz3d.com/","flex_url":"https://www.daz3d.com/","uenc":"aHR0cHM6Ly93d3cuZGF6M2QuY29tL2RhenN0YXRpYy9zbGFiL2dldFByb2R1Y3Rz"};
        if(!daz.apiExecWaitList){
            daz.apiExecWaitList = [];
        }
        //daz.api = new DazApi()
        daz.placeholder = new DazPlaceholder(daz.api)
        daz.cart = new DazCart(daz.api)
        let setCJcookie = true

        $(document).ready(function() {
            $('.js-hide').css('display','none');

            if (setCJcookie == true) {
                // Check if URL parameter 'cjevent' is present and if setCJcookie is true
                // If so, send a request to the API to set the cookie
                var urlParams = new URLSearchParams(window.location.search);
                if (urlParams.has('cjevent')) {
                    var cjevent = urlParams.get('cjevent');
                    // Send a request with query parameter 'cjevent' to the API
                    $.ajax({
                        url: '/set_cje_cookie?cjevent=' + cjevent,
                        type: 'GET',
                        success: function(data) {}
                    });
                }
            }
            daz.placeholder.init();
            window.setTimeout(function() {daz.api.exec.call(daz.api);}, 1);
        });

        $(document).on('click', '.js-gotocart', (e) => {
            e.preventDefault();
            window.location.href = '/checkout/cart'
        })
    </script>
    <script type="text/javascript">
        daz.help.onPage();
    </script>
    </div>
</div>
</body>
</html>
